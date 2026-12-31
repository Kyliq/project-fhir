import json
import os
from pathlib import Path
import psycopg
from psycopg import sql
from dotenv import load_dotenv
import re
import hashlib
import numpy as np
import pandas as pd
from sklearn.datasets import fetch_openml
from collections import Counter

def _first(items):
    """Return the first item of a list, or {} if it's missing/empty."""
    return items[0] if items else {}

def _ref_id(reference):
    """'urn:uuid:abc' or 'Patient/abc' -> 'abc'"""
    if not reference:
        return None
    return reference.split("/")[-1].split(":")[-1]

def save_sql(df, con, table, key):
    """Upsert the encounters DataFrame into Postgres."""
    if df.empty:
        return 0

    cols = list(df.columns)

    query = sql.SQL(
        "INSERT INTO {table} ({cols}) VALUES ({vals}) "
        "ON CONFLICT ({key}) DO UPDATE SET {updates}"
    ).format(
        table=sql.Identifier(table),
        cols=sql.SQL(", ").join(map(sql.Identifier, cols)),
        vals=sql.SQL(", ").join(sql.Placeholder() * len(cols)),
        key=sql.Identifier(key),
        updates=sql.SQL(", ").join(
            sql.SQL("{c} = EXCLUDED.{c}").format(c=sql.Identifier(c))
            for c in cols if c != key
        ),
    )

    # Convert NaN/NaT to None so they are stored as NULL
    clean = df.astype(object).where(df.notna(), None)
    rows = list(clean.itertuples(index=False, name=None))

    with con.cursor() as cur:
        cur.executemany(query, rows)

    return len(rows)

def encounters_to_df(resources):
    """
    Convert a list of FHIR Encounter resources into a DataFrame,
    with one row per encounter.

    Accepts a list of dicts, a single Encounter dict, or a FHIR Bundle.
    """
    if isinstance(resources, dict):
        if resources.get("resourceType") == "Bundle":
            resources = [e.get("resource", {}) for e in resources.get("entry", [])]
        else:
            resources = [resources]

    rows = []
    for r in resources:
        if r.get("resourceType") != "Encounter":
            continue

        enc_type = _first(r.get("type"))
        coding = _first(enc_type.get("coding"))
        practitioner = _first(r.get("participant")).get("individual", {})
        reason = _first(_first(r.get("reasonCode")).get("coding"))
        subject = r.get("subject", {})
        provider = r.get("serviceProvider", {})
        period = r.get("period", {})

        rows.append({
            "encounter_id": r.get("id"),
            "status": r.get("status"),
            #"class_code": r.get("class", {}).get("code"),
            #"type_code": coding.get("code"),
            "display": coding.get("display") or enc_type.get("text"),
            #"reason_code": reason.get("code"),
            #"reason_display": reason.get("display"),
            "patient_id": _ref_id(subject.get("reference")),
            #"patient_name": subject.get("display"),
            #"practitioner_id": _ref_id(practitioner.get("reference")),
            "participant": practitioner.get("display"),
            #"provider_id": _ref_id(provider.get("reference")),
            "serviceprovider": provider.get("display"),
            "startdate": period.get("start"),
            "enddate": period.get("end"),
        })

    df = pd.DataFrame(rows)

    if not df.empty:
        # utc=True handles mixed offsets (e.g. -04:00 and -05:00 from DST)
        df["startdate"] = pd.to_datetime(df["startdate"], utc=True, errors="coerce")
        df["enddate"] = pd.to_datetime(df["enddate"], utc=True, errors="coerce")
        #df["duration_min"] = (df["enddate"] - df["startdate"]).dt.total_seconds() / 60

    return df

def patients_to_df(resources):
    """Convert FHIR Patient resources into a DataFrame, one row per patient."""
    if isinstance(resources, dict):
        if resources.get("resourceType") == "Bundle":
            resources = [e.get("resource", {}) for e in resources.get("entry", [])]
        else:
            resources = [resources]

    rows = []
    for r in resources:
        if r.get("resourceType") != "Patient":
            continue

        # Index extensions by the last part of their URL
        ext = {e["url"].split("/")[-1]: e for e in r.get("extension", [])}

        # Index identifiers by type code (MR, SS, DL, PPN)
        ids = {}
        for i in r.get("identifier", []):
            code = _first(i.get("type", {}).get("coding")).get("code")
            if code:
                ids[code] = i.get("value")

        names = r.get("name", [])
        name = next((n for n in names if n.get("use") == "official"), _first(names))
        phone = next(
            (t.get("value") for t in r.get("telecom", []) if t.get("system") == "phone"),
            None,
        )

        birthplace = ext.get("patient-birthPlace", {}).get("valueAddress", {})
        address = _first(r.get("address"))
        marital = r.get("maritalStatus", {})
        language = _first(r.get("communication")).get("language", {})

        birthplace_parts = [birthplace.get(k) for k in ("city", "state", "country")]
        address_parts = address.get("line", []) + [
            address.get(k) for k in ("city", "state", "postalCode", "country")
        ]

        rows.append({
            "id": r.get("id"),
            "mothersmaidenname": ext.get("patient-mothersMaidenName", {}).get("valueString"),
            "birthsex": ext.get("us-core-birthsex", {}).get("valueCode"),
            "birthplace": ", ".join(p for p in birthplace_parts if p) or None,
            "disability_adjusted_life_years": ext.get("disability-adjusted-life-years", {}).get("valueDecimal"),
            "quality_adjusted_life_years": ext.get("quality-adjusted-life-years", {}).get("valueDecimal"),
            "medical_record_number": ids.get("MR"),
            "social_security_number": ids.get("SS"),
            "driver_s_license": ids.get("DL"),
            "passeport_number": ids.get("PPN"),
            "firstname": " ".join(name.get("given", [])) or None,
            "lastname": name.get("family"),
            "phone": phone,
            "birthdate": r.get("birthDate"),
            "adress": ", ".join(p for p in address_parts if p) or None,
            "maritalstatus": marital.get("text") or _first(marital.get("coding")).get("display"),
            "language_": language.get("text") or _first(language.get("coding")).get("display"),
        })

    df = pd.DataFrame(rows)
    if not df.empty:
        df["birthdate"] = pd.to_datetime(df["birthdate"], errors="coerce").dt.date

    HASH_COLS = [
        "passeport_number",
        "medical_record_number",
        "social_security_number",
        "driver_s_license",
    ]
    def hash_value(s):
        if pd.isna(s):
            return None
        return hashlib.sha256(str(s).encode()).hexdigest()[:12]

    for col in HASH_COLS:
        df[col] = df[col].apply(hash_value)

    return df

def conditions_to_df(resources):
    """Convert FHIR Condition resources into a DataFrame, one row per condition."""
    if isinstance(resources, dict):
        if resources.get("resourceType") == "Bundle":
            resources = [e.get("resource", {}) for e in resources.get("entry", [])]
        else:
            resources = [resources]

    def coding(concept):
        return ((concept or {}).get("coding") or [{}])[0]

    def ref_id(ref):
        value = (ref or {}).get("reference")
        return value.split(":")[-1].split("/")[-1] if value else None

    rows = []
    for r in resources:
        if r.get("resourceType") != "Condition":
            continue

        code = r.get("code") or {}
        rows.append({
            "id": r.get("id"),
            "clinical_condition": code.get("text") or coding(code).get("display"),
            "clinical_status": coding(r.get("clinicalStatus")).get("code"),
            "code": coding(code).get("code"),
            "onsetdatetime": r.get("onsetDateTime"),
            "abatementdatetime": r.get("abatementDateTime"),
            "recordeddate": r.get("recordedDate"),
            "patient_id": ref_id(r.get("subject")),
            "encounter_id": ref_id(r.get("encounter")),
        })

    df = pd.DataFrame(rows)

    # TIMESTAMP has no timezone, so store everything as UTC
    for col in ["onsetdatetime", "abatementdatetime", "recordeddate"]:
        df[col] = pd.to_datetime(df[col], utc=True, format="ISO8601").dt.tz_localize(None)

    return df

def observations_to_df(resources):
    """Convert FHIR Observation resources into a DataFrame, one row per measured value."""
    if isinstance(resources, dict):
        if resources.get("resourceType") == "Bundle":
            resources = [e.get("resource", {}) for e in resources.get("entry", [])]
        else:
            resources = [resources]

    def coding(concept):
        return ((concept or {}).get("coding") or [{}])[0]

    def label(concept):
        return (concept or {}).get("text") or coding(concept).get("display")

    def ref_id(ref):
        value = (ref or {}).get("reference")
        return value.split(":")[-1].split("/")[-1] if value else None

    rows = []
    for r in resources:
        if r.get("resourceType") != "Observation":
            continue

        base = {
            "id": r.get("id"),
            "status": r.get("status"),
            "measure_type": coding((r.get("category") or [{}])[0]).get("code"),
            "measure": label(r.get("code")),
            "effectivedatetime": r.get("effectiveDateTime"),
            "encounter_id": ref_id(r.get("encounter")),
            "patient_id": ref_id(r.get("subject")),
        }

        components = r.get("component") or []
        if "valueQuantity" in r or not components:
            q = r.get("valueQuantity") or {}
            rows.append({**base, "value_": q.get("value"), "unit": q.get("unit")})

        # Blood pressure etc.: one row per component, with a unique id
        for n, c in enumerate(components, start=1):
            q = c.get("valueQuantity") or {}
            rows.append({
                **base,
                "id": f"{r.get('id')}-{n}",
                "measure": label(c.get("code")),
                "value_": q.get("value"),
                "unit": q.get("unit"),
            })

    df = pd.DataFrame(rows)
    df["value_"] = pd.to_numeric(df["value_"])

    df["effectivedatetime"] = pd.to_datetime(
        df["effectivedatetime"], utc=True, format="ISO8601"
    ).dt.tz_localize(None)

    return df

def procedures_to_df(resources):
    if isinstance(resources, dict):
        if resources.get("resourceType") == "Bundle":
            resources = [e.get("resource", {}) for e in resources.get("entry", [])]
        else:
            resources = [resources]


    def coding(concept):
        return ((concept or {}).get("coding") or [{}])[0]

    def ref_id(ref):
        value = (ref or {}).get("reference")
        return value.split(":")[-1].split("/")[-1] if value else None

    rows = []
    for r in resources:
        if r.get("resourceType") != "Procedure":
            continue

        code = r.get("code") or {}
        period = r.get("performedPeriod") or {}
        rows.append({
            "id": r.get("id"),
            "status": r.get("status"),
            # Some procedures have a single date instead of a period
            "period_start": period.get("start") or r.get("performedDateTime"),
            "period_end": period.get("end"),
            "procedure_name": code.get("text") or coding(code).get("display"),
            "condition_id": ref_id((r.get("reasonReference") or [{}])[0]),
            "patient_id": ref_id(r.get("subject")),
            "encounter_id": ref_id(r.get("encounter")),
        })
    df = pd.DataFrame(rows)
    # TIMESTAMP has no timezone, so store as UTC
    for col in ["period_start", "period_end"]:
        df[col] = pd.to_datetime(df[col], utc=True, format="ISO8601").dt.tz_localize(None)

    return df

load_dotenv(Path(__file__).with_name(".env"))

with open("fhir/Adolph80_Williamson769_2de9315e-3784-4802-944a-926bcd8febd4.json", "r", encoding="utf-8") as f:
    data = json.load(f)

with psycopg.connect(
    host="localhost",
    port=5432,
    user=os.environ["POSTGRES_USER"],
    password=os.environ["POSTGRES_PASSWORD"],
    dbname=os.environ["POSTGRES_DB"],
) as con:
    save_sql(patients_to_df(data), con, "patient", "id")
    n = save_sql(encounters_to_df(data), con,"encounters", "encounter_id")
    print(f"Saved {n} encounters")
    n=save_sql(conditions_to_df(data), con, "conditions", "id")
    print(f"Saved {n} conditions")
    n=save_sql(observations_to_df(data), con, "observation", "id")
    print(f"Saved {n} observations")
    n=save_sql(procedures_to_df(data), con, "procedures", "id")
    print(f"Saved {n} procedures")