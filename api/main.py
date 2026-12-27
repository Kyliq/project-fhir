import os
from datetime import datetime, timedelta, timezone
from typing import Annotated, Literal

import jwt
from fastapi import Depends, FastAPI, HTTPException, Query
from fastapi.security import OAuth2PasswordBearer, OAuth2PasswordRequestForm
from pydantic import BaseModel, ConfigDict, Field, PastDate
from sqlalchemy import URL, Connection, create_engine, text
from sqlalchemy.exc import IntegrityError

SECRET = os.environ["JWT_SECRET"]
engine = create_engine(
    URL.create(
        "postgresql+psycopg",
        username=os.environ["POSTGRES_USER"],
        password=os.environ["POSTGRES_PASSWORD"],
        host=os.getenv("DB_HOST", "localhost"),
        port=int(os.getenv("DB_PORT", "5432")),
        database=os.environ["POSTGRES_DB"],
    ),
    pool_pre_ping=True,
)
app = FastAPI(title="Clinical API")
oauth2 = OAuth2PasswordBearer(tokenUrl="token")


def get_db():
    with engine.connect() as conn:
        yield conn


DB = Annotated[Connection, Depends(get_db)]


def fetch_all(db, sql, **params):
    return [dict(r) for r in db.execute(text(sql), params).mappings()]


def fetch_one(db, sql, **params):
    row = db.execute(text(sql), params).mappings().first()
    return dict(row) if row else None


# ---------- Authentication and permissions ----------
@app.post("/token")
def login(form: Annotated[OAuth2PasswordRequestForm, Depends()], db: DB):
    user = fetch_one(
        db,
        """SELECT id FROM users
           WHERE username = :username
             AND password_hash = crypt(:password, password_hash)""",
        username=form.username,
        password=form.password,
    )
    if user is None:
        raise HTTPException(401, "Incorrect username or password")
    expires = datetime.now(timezone.utc) + timedelta(minutes=30)
    token = jwt.encode({"sub": str(user["id"]), "exp": expires}, SECRET, "HS256")
    return {"access_token": token, "token_type": "bearer"}


def current_user(token: Annotated[str, Depends(oauth2)], db: DB):
    error = HTTPException(
        401, "Invalid or expired token", {"WWW-Authenticate": "Bearer"}
    )
    try:
        payload = jwt.decode(
            token, SECRET, algorithms=["HS256"],
            options={"require": ["sub", "exp"]},
        )
        user_id = int(payload["sub"])
    except (jwt.InvalidTokenError, ValueError):
        raise error
    user = fetch_one(
        db, "SELECT id, role, patient_id FROM users WHERE id = :id", id=user_id
    )
    if user is None:
        raise error
    return user


User = Annotated[dict, Depends(current_user)]


def allow(*roles):
    def check(user: User):
        if user["role"] not in roles:
            raise HTTPException(403, "Not permitted")
        return user
    return check


def readable_patient(patient_id: int, user: User, db: DB):
    """Staff can read any patient; patients can read only themselves."""
    if user["role"] == "patient":
        if user["patient_id"] != patient_id:
            raise HTTPException(403, "Not permitted")
    elif user["role"] not in ("clinician", "data_manager"):
        raise HTTPException(403, "Not permitted")
    return find_patient(db, patient_id)


def find_patient(db, patient_id):
    patient = fetch_one(
        db, "SELECT * FROM patients WHERE id = :id", id=patient_id
    )
    if patient is None:
        raise HTTPException(404, "Patient not found")
    return patient


Patient = Annotated[dict, Depends(readable_patient)]


# ---------- Request bodies ----------
class PatientIn(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)
    mrn: str = Field(min_length=1, max_length=50)
    full_name: str = Field(min_length=1, max_length=200)
    date_of_birth: PastDate
    sex: Literal["female", "male", "other", "unknown"]


class CommentIn(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)
    body: str = Field(min_length=1, max_length=5000)


# ---------- Endpoints ----------
@app.get("/patients", dependencies=[Depends(allow("clinician", "data_manager"))])
def list_patients(
    db: DB,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
):
    return fetch_all(
        db, "SELECT * FROM patients ORDER BY id LIMIT :limit OFFSET :offset",
        limit=limit, offset=offset,
    )


@app.post("/patients", status_code=201,
          dependencies=[Depends(allow("data_manager"))])
def register_patient(data: PatientIn, db: DB):
    try:
        patient = fetch_one(
            db,
            """INSERT INTO patients (mrn, full_name, date_of_birth, sex)
               VALUES (:mrn, :full_name, :date_of_birth, :sex) RETURNING *""",
            **data.model_dump(),
        )
        db.commit()
    except IntegrityError:
        raise HTTPException(409, "MRN already exists")
    return patient


@app.get("/patients/{patient_id}")
def patient_summary(patient: Patient, db: DB):
    counts = fetch_one(
        db,
        """SELECT
             (SELECT count(*) FROM encounters WHERE patient_id = :id) AS encounter_count,
             (SELECT count(*) FROM observations WHERE patient_id = :id) AS observation_count,
             (SELECT max(started_at) FROM encounters WHERE patient_id = :id) AS last_encounter_at""",
        id=patient["id"],
    )
    return patient | counts


@app.get("/patients/{patient_id}/encounters")
def list_encounters(patient: Patient, db: DB):
    return fetch_all(
        db,
        "SELECT * FROM encounters WHERE patient_id = :id ORDER BY started_at DESC",
        id=patient["id"],
    )


@app.get("/patients/{patient_id}/observations")
def list_observations(patient: Patient, db: DB, code: str | None = None):
    return fetch_all(
        db,
        """SELECT * FROM observations
           WHERE patient_id = :id
             AND (CAST(:code AS text) IS NULL OR code = :code)
           ORDER BY observed_at DESC""",
        id=patient["id"], code=code,
    )


@app.get("/patients/{patient_id}/comments")
def list_comments(patient: Patient, db: DB):
    return fetch_all(
        db,
        """SELECT c.id, c.body, c.created_at, u.username AS author
           FROM comments c JOIN users u ON u.id = c.author_id
           WHERE c.patient_id = :id ORDER BY c.created_at, c.id""",
        id=patient["id"],
    )


@app.post("/patients/{patient_id}/comments", status_code=201)
def add_comment(
    patient_id: int,
    data: CommentIn,
    user: Annotated[dict, Depends(allow("clinician"))],
    db: DB,
):
    find_patient(db, patient_id)
    comment = fetch_one(
        db,
        """INSERT INTO comments (patient_id, author_id, body)
           VALUES (:patient_id, :author_id, :body) RETURNING *""",
        patient_id=patient_id, author_id=user["id"], body=data.body,
    )
    db.commit()
    return comment