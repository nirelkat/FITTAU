CREATE DATABASE IF NOT EXISTS fittau;
USE fittau;

CREATE TABLE Managers (
    m_id        VARCHAR(9)   NOT NULL,
    full_name   VARCHAR(100) NOT NULL,
    phone_num   VARCHAR(15)  NOT NULL,
    b_date      DATE         NOT NULL,
    email       VARCHAR(100) NOT NULL,
    password    VARCHAR(255) NOT NULL,
    PRIMARY KEY (m_id),
    UNIQUE (email),
    CONSTRAINT chk_managers_id    CHECK (m_id REGEXP '^[0-9]{9}$'),
    CONSTRAINT chk_managers_email CHECK (email LIKE '%_@_%.__%')
);

CREATE TABLE Trainees (
    trainee_id       VARCHAR(9)   NOT NULL,
    full_name        VARCHAR(100) NOT NULL,
    phone_num        VARCHAR(15)  NOT NULL,
    b_date           DATE         NOT NULL,
    email            VARCHAR(100) NOT NULL,
    password         VARCHAR(255) NOT NULL,
    city             VARCHAR(50)  NOT NULL,
    street           VARCHAR(50)  NOT NULL,
    house_num        INT          NOT NULL,
    reg_date         DATE         NOT NULL,
    manager_approval BOOLEAN      NOT NULL DEFAULT FALSE,
    h_declaration    BOOLEAN      NOT NULL DEFAULT FALSE,
    PRIMARY KEY (trainee_id),
    UNIQUE (email),
    CONSTRAINT chk_trainees_id    CHECK (trainee_id REGEXP '^[0-9]{9}$'),
    CONSTRAINT chk_trainees_email CHECK (email LIKE '%_@_%.__%'),
    CONSTRAINT chk_trainees_house CHECK (house_num > 0),
    CONSTRAINT chk_trainees_dates CHECK (reg_date > b_date)
);

CREATE TABLE Subscription (
    sub_name   VARCHAR(30)  NOT NULL,
    price      DECIMAL(8,2) NOT NULL,
    dur_month  INT          NOT NULL,
    PRIMARY KEY (sub_name),
    CONSTRAINT chk_sub_price CHECK (price > 0),
    CONSTRAINT chk_sub_dur   CHECK (dur_month IN (1, 12))
);

CREATE TABLE Purchases (
    trainee_id VARCHAR(9)   NOT NULL,
    sub_name   VARCHAR(30)  NOT NULL,
    date_time  DATETIME     NOT NULL,
    charge     DECIMAL(8,2) NOT NULL,
    PRIMARY KEY (trainee_id, date_time),
    FOREIGN KEY (trainee_id) REFERENCES Trainees(trainee_id),
    FOREIGN KEY (sub_name)   REFERENCES Subscription(sub_name),
    CONSTRAINT chk_purchases_charge CHECK (charge > 0)
);

CREATE TABLE Weekly_Time_Slot (
    slot_id     INT     NOT NULL,
    weekday     INT     NOT NULL,
    start_time  TIME    NOT NULL,
    is_spec     BOOLEAN NOT NULL,
    PRIMARY KEY (slot_id),
    UNIQUE (weekday, start_time),
    CONSTRAINT chk_slot_weekday CHECK (weekday BETWEEN 1 AND 7)
);

CREATE TABLE Trainer (
    trainer_id  VARCHAR(9)   NOT NULL,
    full_name   VARCHAR(100) NOT NULL,
    phone_num   VARCHAR(15)  NOT NULL,
    b_date      DATE         NOT NULL,
    remove_date DATE         NULL,
    PRIMARY KEY (trainer_id),
    CONSTRAINT chk_trainer_id     CHECK (trainer_id REGEXP '^[0-9]{9}$'),
    CONSTRAINT chk_trainer_remove CHECK (remove_date IS NULL OR remove_date > b_date)
);

CREATE TABLE Special_Type (
    name        VARCHAR(50)  NOT NULL,
    difficulty  INT          NOT NULL,
    max_p       INT          NOT NULL,
    price       DECIMAL(8,2) NOT NULL,
    PRIMARY KEY (name),
    CONSTRAINT chk_type_difficulty CHECK (difficulty BETWEEN 1 AND 5),
    CONSTRAINT chk_type_maxp       CHECK (max_p BETWEEN 1 AND 20),
    CONSTRAINT chk_type_price      CHECK (price > 0)
);

CREATE TABLE Qualification (
    name        VARCHAR(50) NOT NULL,
    trainer_id  VARCHAR(9)  NOT NULL,
    PRIMARY KEY (name, trainer_id),
    FOREIGN KEY (name)       REFERENCES Special_Type(name),
    FOREIGN KEY (trainer_id) REFERENCES Trainer(trainer_id)
);

CREATE TABLE Trainings (
    slot_id       INT        NOT NULL,
    t_date        DATE       NOT NULL,
    trainer_id    VARCHAR(9) NOT NULL,
    assign_m_id   VARCHAR(9) NOT NULL,
    PRIMARY KEY (slot_id, t_date),
    FOREIGN KEY (slot_id)     REFERENCES Weekly_Time_Slot(slot_id),
    FOREIGN KEY (trainer_id)  REFERENCES Trainer(trainer_id),
    FOREIGN KEY (assign_m_id) REFERENCES Managers(m_id)
);

CREATE TABLE Special (
    slot_id  INT         NOT NULL,
    s_date   DATE        NOT NULL,
    name     VARCHAR(50) NOT NULL,
    PRIMARY KEY (slot_id, s_date),
    FOREIGN KEY (slot_id, s_date) REFERENCES Trainings(slot_id, t_date),
    FOREIGN KEY (name)            REFERENCES Special_Type(name)
);

CREATE TABLE Trainings_Register (
    slot_id      INT          NOT NULL,
    t_date       DATE         NOT NULL,
    trainee_id   VARCHAR(9)   NOT NULL,
    charge       DECIMAL(8,2) NOT NULL DEFAULT 0,
    is_canceled  BOOLEAN      NOT NULL DEFAULT FALSE,
    PRIMARY KEY (slot_id, t_date, trainee_id),
    FOREIGN KEY (slot_id, t_date) REFERENCES Trainings(slot_id, t_date),
    FOREIGN KEY (trainee_id)      REFERENCES Trainees(trainee_id),
    CONSTRAINT chk_register_charge CHECK (charge >= 0)
);
