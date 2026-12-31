CREATE EXTENSION pgcrypto;

CREATE TABLE Patient(
   id TEXT ,
   mothersMaidenName TEXT ,
   birthsex TEXT ,
   birthplace TEXT ,
   disability_adjusted_life_years DOUBLE PRECISION,
   quality_adjusted_life_years DOUBLE PRECISION,
   Medical_Record_Number TEXT  NOT NULL,
   Social_Security_Number TEXT ,
   Driver_s_License TEXT ,
   passeport_number TEXT ,
   FirstName TEXT ,
   LastName TEXT ,
   phone TEXT ,
   birthdate DATE,
   adress VARCHAR(100) ,
   maritalStatus TEXT ,
   language_ TEXT ,
   PRIMARY KEY(id)
);

CREATE TABLE Encounters(
   encounter_id TEXT ,
   display TEXT ,
   status TEXT ,
   participant TEXT ,
   startdate TIMESTAMP,
   enddate TIMESTAMP,
   serviceProvider TEXT ,
   patient_id TEXT  NOT NULL,
   PRIMARY KEY(encounter_id),
   FOREIGN KEY(patient_id) REFERENCES Patient(id)
);

CREATE TABLE conditions(
   id TEXT ,
   clinical_condition TEXT ,
   clinical_status TEXT ,
   code TEXT ,
   onsetDateTime TIMESTAMP,
   abatementDateTime TIMESTAMP,
   recordedDate TIMESTAMP,
   patient_id TEXT  NOT NULL,
   encounter_id TEXT  NOT NULL,
   PRIMARY KEY(id),
   FOREIGN KEY(patient_id) REFERENCES Patient(id),
   FOREIGN KEY(encounter_id) REFERENCES Encounters(encounter_id)
);


CREATE TABLE comments(
   id TEXT ,
   author TEXT ,
   role TEXT ,
   comment_creation TIMESTAMP,
   comment TEXT,
   patient_id TEXT  NOT NULL,
   PRIMARY KEY(id),
   FOREIGN KEY(patient_id) REFERENCES Patient(id)
);

CREATE TABLE Observation(
   ID TEXT,
   status TEXT,
   measure_type TEXT,
   measure VARCHAR(100),
   effectiveDateTime TIMESTAMP,
   value_ DOUBLE PRECISION,
   unit TEXT,
   encounter_id TEXT  NOT NULL,
   patient_id TEXT  NOT NULL,
   PRIMARY KEY(ID),
   FOREIGN KEY(encounter_id) REFERENCES Encounters(encounter_id),
   FOREIGN KEY(patient_id) REFERENCES Patient(id)
);

CREATE TABLE Procedures(
   ID TEXT ,
   status TEXT ,
   period_start TIMESTAMP,
   period_end TIMESTAMP,
   procedure_name TEXT ,
   condition_id TEXT ,
   patient_id TEXT  NOT NULL,
   encounter_id TEXT  NOT NULL,
   PRIMARY KEY(ID),
   FOREIGN KEY(condition_id) REFERENCES conditions(id),
   FOREIGN KEY(patient_id) REFERENCES Patient(id),
   FOREIGN KEY(encounter_id) REFERENCES Encounters(encounter_id)
);

CREATE TABLE users (
    id            INT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    username      TEXT NOT NULL UNIQUE,
    password_hash TEXT NOT NULL,
    role          TEXT NOT NULL CHECK (role IN ('clinician', 'patient', 'data_manager')),
    patient_id    VARCHAR UNIQUE REFERENCES patient(id),
    CHECK ((role = 'patient') = (patient_id IS NOT NULL))
);

CREATE INDEX ON encounters (patient_id);
CREATE INDEX ON observation (id);
CREATE INDEX ON comments (patient_id);

-- Make comments append-only in the database too
CREATE FUNCTION reject_comment_change() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    RAISE EXCEPTION 'comments are append-only';
END;
$$;

CREATE TRIGGER comments_append_only
BEFORE UPDATE OR DELETE OR TRUNCATE ON comments
FOR EACH STATEMENT EXECUTE FUNCTION reject_comment_change();
