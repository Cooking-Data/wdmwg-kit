-- Postgres version. Tickets stay here; the kit reads one view.
create schema if not exists wdmwg;
set search_path to wdmwg;

CREATE TABLE IF NOT EXISTS TICKETS (
  TICKET_KEY  varchar(40) PRIMARY KEY,
  TITLE       varchar(500),
  BODY        varchar(20000),
  STATE       varchar(30),
  LABELS      varchar(2000),     -- JSON array, e.g. ["bug","product:Reporting Hub"]
  CREATED_AT  TIMESTAMP,
  CLOSED_AT   TIMESTAMP,
  PERIOD_ID   varchar(40),
  ASSIGNEES   varchar(2000),     -- JSON array of logins
  REVIEWERS   varchar(2000),
  COMMENTS    varchar(200000)    -- JSON array of {"author": login, "body": text}
);

CREATE OR REPLACE VIEW WDMWG_PERIOD_TICKETS AS
SELECT TICKET_KEY, TITLE, BODY, STATE, LABELS, CREATED_AT, CLOSED_AT, PERIOD_ID, ASSIGNEES, REVIEWERS, COMMENTS
FROM TICKETS;

-- One analysis per period, so you can compare periods later.
create table if not exists wdmwg.analyses (
  period_id varchar(40),
  output    jsonb,
  saved_at  timestamp default now()
);
