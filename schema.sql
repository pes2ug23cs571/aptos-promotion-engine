CREATE TABLE versions(id BIGSERIAL PRIMARY KEY,rules JSONB NOT NULL);
INSERT INTO versions(rules) VALUES ('[]');
CREATE TABLE quotes(id TEXT PRIMARY KEY,version BIGINT REFERENCES versions(id),context JSONB NOT NULL,result JSONB NOT NULL);
CREATE TABLE claims(customer TEXT,rule TEXT,claimed_at TIMESTAMPTZ NOT NULL,PRIMARY KEY(customer,rule));
CREATE TABLE orders(quote_id TEXT PRIMARY KEY REFERENCES quotes(id),result JSONB NOT NULL,redeemed_at TIMESTAMPTZ);
CREATE INDEX orders_redeemed_at_idx ON orders(redeemed_at);
CREATE TABLE refunds(quote_id TEXT REFERENCES orders(quote_id),line INTEGER,quantity INTEGER,amount BIGINT);

CREATE INDEX quotes_customer_idx ON quotes ((context->>'customer'));
