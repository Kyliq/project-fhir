CREATE EXTENSION pgcrypto;

CREATE TABLE Patient(
   id VARCHAR(50) ,
   mothersMaidenName VARCHAR(50) ,
   birthsex VARCHAR(50) ,
   birthplace VARCHAR(50) ,
   disability_adjusted_life_years DOUBLE PRECISION,
   quality_adjusted_life_years DOUBLE PRECISION,
   Medical_Record_Number VARCHAR(50)  NOT NULL,
   Social_Security_Number VARCHAR(50) ,
   Driver_s_License VARCHAR(50) ,
   passeport_number VARCHAR(50) ,
   FirstName VARCHAR(50) ,
   LastName VARCHAR(50) ,
   phone VARCHAR(50) ,
   birthdate DATE,
   adress VARCHAR(100) ,
   maritalStatus VARCHAR(50) ,
   language_ VARCHAR(50) ,
   PRIMARY KEY(id)
);

CREATE TABLE Encounters(
   encounter_id VARCHAR(50) ,
   display VARCHAR(50) ,
   status VARCHAR(50) ,
   participant VARCHAR(50) ,
   startdate TIMESTAMP,
   enddate TIMESTAMP,
   serviceProvider VARCHAR(50) ,
   patient_id VARCHAR(50)  NOT NULL,
   PRIMARY KEY(encounter_id),
   FOREIGN KEY(patient_id) REFERENCES Patient(id)
);

CREATE TABLE conditions(
   id VARCHAR(50) ,
   clinical_condition VARCHAR(50) ,
   clinical_status VARCHAR(50) ,
   code VARCHAR(50) ,
   onsetDateTime TIMESTAMP,
   abatementDateTime TIMESTAMP,
   recordedDate TIMESTAMP,
   patient_id VARCHAR(50)  NOT NULL,
   encounter_id VARCHAR(50)  NOT NULL,
   PRIMARY KEY(id),
   FOREIGN KEY(patient_id) REFERENCES Patient(id),
   FOREIGN KEY(encounter_id) REFERENCES Encounters(encounter_id)
);


CREATE TABLE comments(
   id VARCHAR(50) ,
   author VARCHAR(50) ,
   role VARCHAR(50) ,
   comment_creation TIMESTAMP,
   comment TEXT,
   ID_1 VARCHAR(50)  NOT NULL,
   PRIMARY KEY(id),
   FOREIGN KEY(ID_1) REFERENCES Patient(ID)
);

CREATE TABLE Observation(
   ID VARCHAR(50),
   status VARCHAR(50),
   measure_type VARCHAR(50),
   measure VARCHAR(100),
   effectiveDateTime TIMESTAMP,
   value_ DOUBLE PRECISION,
   unit VARCHAR(50),
   encounter_id VARCHAR(50)  NOT NULL,
   patient_id VARCHAR(50)  NOT NULL,
   PRIMARY KEY(ID),
   FOREIGN KEY(encounter_id) REFERENCES Encounters(encounter_id),
   FOREIGN KEY(patient_id) REFERENCES Patient(id)
);

CREATE TABLE Procedures(
   ID VARCHAR(50) ,
   status VARCHAR(50) ,
   period_start TIMESTAMP,
   period_end TIMESTAMP,
   procedure_name VARCHAR(50) ,
   condition_id VARCHAR(50) ,
   patient_id VARCHAR(50)  NOT NULL,
   encounter_id VARCHAR(50)  NOT NULL,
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
    patient_id    INT UNIQUE REFERENCES patient(id),
    CHECK ((role = 'patient') = (patient_id IS NOT NULL))
);

CREATE INDEX ON encounters (patient_id);
CREATE INDEX ON observations (patient_id, code);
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

INSERT INTO users (username, password_hash, role, patient_id) VALUES
    ('clinician', crypt('demo123', gen_salt('bf', 12)), 'clinician', NULL),
    ('manager',   crypt('demo123', gen_salt('bf', 12)), 'data_manager', NULL),
    ('alice',     crypt('demo123', gen_salt('bf', 12)), 'patient', 1);
