-- schema/ddl.sql
-- InsightSQL star schema for pharma sales data

DROP TABLE IF EXISTS sales_fact CASCADE;
DROP TABLE IF EXISTS product_dim CASCADE;
DROP TABLE IF EXISTS location_dim CASCADE;
DROP TABLE IF EXISTS channel_dim CASCADE;
DROP TABLE IF EXISTS rep_dim CASCADE;
DROP TABLE IF EXISTS distributor_dim CASCADE;
DROP TABLE IF EXISTS customer_dim CASCADE;
DROP TABLE IF EXISTS date_dim CASCADE;

-- ===================================================
-- PRODUCT DIMENSION
-- ===================================================
CREATE TABLE product_dim (
    product_key       INTEGER GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    product_name      VARCHAR(255) NOT NULL,
    product_class     VARCHAR(100),
    created_at        TIMESTAMP NOT NULL DEFAULT now(),
    UNIQUE (product_name, product_class)
);

-- ===================================================
-- LOCATION DIMENSION
-- ===================================================
CREATE TABLE location_dim (
    location_key      INTEGER GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    city              VARCHAR(150) NOT NULL,
    country           VARCHAR(100) NOT NULL,
    latitude          NUMERIC(9,6),
    longitude          NUMERIC(9,6),
    created_at        TIMESTAMP NOT NULL DEFAULT now(),
    UNIQUE (city, country)
);

-- ===================================================
-- CHANNEL DIMENSION
-- ===================================================
CREATE TABLE channel_dim (
    channel_key       INTEGER GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    channel           VARCHAR(100) NOT NULL,
    sub_channel       VARCHAR(100),
    created_at        TIMESTAMP NOT NULL DEFAULT now(),
    UNIQUE (channel, sub_channel)
);

-- ===================================================
-- REP DIMENSION
-- ===================================================
CREATE TABLE rep_dim (
    rep_key           INTEGER GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    rep_name          VARCHAR(150) NOT NULL,
    manager           VARCHAR(150),
    sales_team        VARCHAR(100),
    created_at        TIMESTAMP NOT NULL DEFAULT now(),
    UNIQUE (rep_name, manager, sales_team)
);

-- ===================================================
-- CUSTOMER DIMENSION
-- (separated out — one distributor can serve many customers)
-- ===================================================
CREATE TABLE customer_dim (
    customer_key      INTEGER GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    customer_name     VARCHAR(255) NOT NULL,
    created_at        TIMESTAMP NOT NULL DEFAULT now(),
    UNIQUE (customer_name)
);

-- ===================================================
-- DISTRIBUTOR DIMENSION
-- ===================================================
CREATE TABLE distributor_dim (
    distributor_key   INTEGER GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    distributor_name  VARCHAR(255) NOT NULL,
    created_at        TIMESTAMP NOT NULL DEFAULT now(),
    UNIQUE (distributor_name)
);

-- ===================================================
-- DATE DIMENSION
-- (only Month/Year available in source data — quarter is derivable)
-- ===================================================
CREATE TABLE date_dim (
    date_key          INTEGER GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    month             INTEGER NOT NULL CHECK (month BETWEEN 1 AND 12),
    year              INTEGER NOT NULL,
    quarter           INTEGER NOT NULL CHECK (quarter BETWEEN 1 AND 4),
    created_at        TIMESTAMP NOT NULL DEFAULT now(),
    UNIQUE (month, year)
);

-- ===================================================
-- FACT TABLE
-- Grain: one row per original CSV transaction row
-- ===================================================
CREATE TABLE sales_fact (
    sales_fact_id     BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,

    product_key       INTEGER NOT NULL REFERENCES product_dim(product_key),
    location_key      INTEGER NOT NULL REFERENCES location_dim(location_key),
    channel_key       INTEGER NOT NULL REFERENCES channel_dim(channel_key),
    rep_key           INTEGER NOT NULL REFERENCES rep_dim(rep_key),
    distributor_key   INTEGER NOT NULL REFERENCES distributor_dim(distributor_key),
    customer_key      INTEGER NOT NULL REFERENCES customer_dim(customer_key),
    date_key          INTEGER NOT NULL REFERENCES date_dim(date_key),

    quantity          INTEGER NOT NULL,               -- signed: negative = return
    price             NUMERIC(12,2) NOT NULL CHECK (price >= 0),
    sales_amount      NUMERIC(14,2) NOT NULL,          -- can be negative for returns

    -- derived column: no CHECK constraint blocking negative quantity,
    -- since negatives are legitimate returns, not bad data
    transaction_type  VARCHAR(10) GENERATED ALWAYS AS (
                          CASE WHEN quantity >= 0 THEN 'sale' ELSE 'return' END
                      ) STORED,

    created_at        TIMESTAMP NOT NULL DEFAULT now()
);

-- ===================================================
-- INDEXES for common query patterns
-- ===================================================
CREATE INDEX idx_sales_fact_product   ON sales_fact(product_key);
CREATE INDEX idx_sales_fact_location  ON sales_fact(location_key);
CREATE INDEX idx_sales_fact_channel   ON sales_fact(channel_key);
CREATE INDEX idx_sales_fact_rep       ON sales_fact(rep_key);
CREATE INDEX idx_sales_fact_distrib   ON sales_fact(distributor_key);
CREATE INDEX idx_sales_fact_customer  ON sales_fact(customer_key);
CREATE INDEX idx_sales_fact_date      ON sales_fact(date_key);
CREATE INDEX idx_sales_fact_txn_type  ON sales_fact(transaction_type);

-- composite indexes for likely NL2SQL query patterns
CREATE INDEX idx_sales_fact_date_product   ON sales_fact(date_key, product_key);
CREATE INDEX idx_sales_fact_date_location  ON sales_fact(date_key, location_key);