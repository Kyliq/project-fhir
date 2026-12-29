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
            "type_display": coding.get("display") or enc_type.get("text"),
            #"reason_code": reason.get("code"),
            #"reason_display": reason.get("display"),
            "patient_id": _ref_id(subject.get("reference")),
            #"patient_name": subject.get("display"),
            #"practitioner_id": _ref_id(practitioner.get("reference")),
            "practitioner_name": practitioner.get("display"),
            #"provider_id": _ref_id(provider.get("reference")),
            "provider_name": provider.get("display"),
            "start": period.get("start"),
            "end": period.get("end"),
        })

    df = pd.DataFrame(rows)

    if not df.empty:
        # utc=True handles mixed offsets (e.g. -04:00 and -05:00 from DST)
        df["start"] = pd.to_datetime(df["start"], utc=True, errors="coerce")
        df["end"] = pd.to_datetime(df["end"], utc=True, errors="coerce")
        #df["duration_min"] = (df["end"] - df["start"]).dt.total_seconds() / 60

    with psycopg.connect(
    host="localhost",
    port=5432,
    user=os.environ["POSTGRES_USER"],
    password=os.environ["POSTGRES_PASSWORD"],
    dbname=os.environ["POSTGRES_DB"],) as con:
    # Read rows
        rows = con.execute("SELECT * from patient;",).fetchall()

    return df

def save_encounters(df, con, table="Encounters", key="encounter_id"):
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

load_dotenv(Path(__file__).with_name(".env"))

with open("fhir/Adolph80_Williamson769_2de9315e-3784-4802-944a-926bcd8febd4.json", "r", encoding="utf-8") as f:
    data = json.load(f)

df = encounters_to_df(data)

with psycopg.connect(
    host="localhost",
    port=5432,
    user=os.environ["POSTGRES_USER"],
    password=os.environ["POSTGRES_PASSWORD"],
    dbname=os.environ["POSTGRES_DB"],
) as con:
    n = save_encounters(df, con)
    print(f"Saved {n} encounters")

counts = Counter(
    entry["resource"]["resourceType"]
    for entry in data.get("entry", [])
    if "resource" in entry and "resourceType" in entry["resource"]
)

encounter=[entry["resource"]for entry in data.get("entry", [])if "resource" in entry and entry["resource"].get("resourceType") == "Encounter"]

ecs=encounters_to_df(data)
print(ecs)

