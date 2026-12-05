-- СРО №15, вариант 23. Схема учёта лабораторного оборудования.

CREATE TABLE IF NOT EXISTS persons (
    id          SERIAL PRIMARY KEY,
    full_name   VARCHAR(150) NOT NULL,
    position    VARCHAR(100),
    department  VARCHAR(100)
);

CREATE TABLE IF NOT EXISTS equipment (
    id               SERIAL PRIMARY KEY,
    inventory_number VARCHAR(50)  NOT NULL UNIQUE,   -- инвентарный номер уникален
    name             VARCHAR(150) NOT NULL,
    category         VARCHAR(100),
    status           VARCHAR(20)  NOT NULL DEFAULT 'available'
                     CHECK (status IN ('available', 'in_use', 'maintenance', 'written_off')),
    purchase_date    DATE
);

CREATE TABLE IF NOT EXISTS usage_history (
    id           SERIAL PRIMARY KEY,
    equipment_id INTEGER NOT NULL REFERENCES equipment(id) ON DELETE CASCADE,
    person_id    INTEGER NOT NULL REFERENCES persons(id)   ON DELETE RESTRICT,
    issued_at    TIMESTAMP NOT NULL DEFAULT NOW(),
    returned_at  TIMESTAMP,
    note         TEXT
);

-- Ускоряет поиск открытой записи выдачи по единице оборудования
CREATE INDEX IF NOT EXISTS idx_usage_open
    ON usage_history (equipment_id) WHERE returned_at IS NULL;

CREATE INDEX IF NOT EXISTS idx_equipment_status ON equipment (status);
