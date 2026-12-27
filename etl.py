import json
import os
from pathlib import Path

import psycopg
from dotenv import load_dotenv

load_dotenv(Path(__file__).with_name(".env"))

with open("fhir/Adolph80_Williamson769_2de9315e-3784-4802-944a-926bcd8febd4.json", "r", encoding="utf-8") as f:
    data = json.load(f)

from collections import Counter

counts = Counter(
    entry["resource"]["resourceType"]
    for entry in data.get("entry", [])
    if "resource" in entry and "resourceType" in entry["resource"]
)

print(dict(counts))

with psycopg.connect(
    host="localhost",
    port=5432,
    user=os.environ["POSTGRES_USER"],
    password=os.environ["POSTGRES_PASSWORD"],
    dbname=os.environ["POSTGRES_DB"],
) as con:
    # Read rows
    rows = con.execute(
        "SELECT * from patient;",
    ).fetchall()
