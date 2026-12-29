PRAGMA foreign_keys = ON;
CREATE TABLE IF NOT EXISTS accounts (
  login TEXT PRIMARY KEY, salt TEXT NOT NULL, verifier BLOB NOT NULL
) STRICT;
CREATE TABLE IF NOT EXISTS buildings (
  number INTEGER PRIMARY KEY, id TEXT UNIQUE NOT NULL, name TEXT NOT NULL
) STRICT;
CREATE TABLE IF NOT EXISTS members (
  building TEXT REFERENCES buildings(id), login TEXT REFERENCES accounts,
  role TEXT NOT NULL CHECK(role IN ('owner','occupant','officer')),
  PRIMARY KEY(building,login)
) STRICT;
CREATE UNIQUE INDEX IF NOT EXISTS owner ON members(building) WHERE role='owner';
CREATE INDEX IF NOT EXISTS by_account ON members(login,building);
CREATE TABLE IF NOT EXISTS floors (
  id TEXT PRIMARY KEY, building TEXT NOT NULL REFERENCES buildings(id),
  name TEXT NOT NULL COLLATE NOCASE, code TEXT NOT NULL,
  UNIQUE(building,id), UNIQUE(building,name), UNIQUE(building,code)
) STRICT;
CREATE TABLE IF NOT EXISTS rooms (
  id TEXT PRIMARY KEY, building TEXT NOT NULL, floorId TEXT NOT NULL,
  name TEXT NOT NULL, code TEXT NOT NULL,
  FOREIGN KEY(building,floorId) REFERENCES floors(building,id),
  UNIQUE(building,id), UNIQUE(floorId,code)
) STRICT;

-- Factory and receiver are both local in this simulator. Only the factory holds
-- disposable device credentials. None are exported to a viewer or a real device.
CREATE TABLE IF NOT EXISTS fixtures (
  id TEXT PRIMARY KEY, building TEXT NOT NULL REFERENCES buildings(id),
  kind TEXT NOT NULL CHECK(kind IN ('gateway','node')),
  secret TEXT NOT NULL, pairingHash TEXT, expires INTEGER NOT NULL,
  enabled INTEGER NOT NULL DEFAULT 1, hot INTEGER NOT NULL DEFAULT 0,
  UNIQUE(building,id)
) STRICT;
CREATE TABLE IF NOT EXISTS devices (
  id TEXT PRIMARY KEY, building TEXT NOT NULL, credentialHash TEXT NOT NULL,
  gatewayId TEXT, roomId TEXT UNIQUE,
  CHECK((roomId IS NULL) = (gatewayId IS NULL)),
  UNIQUE(building,id),
  FOREIGN KEY(building,id) REFERENCES fixtures(building,id),
  FOREIGN KEY(building,gatewayId) REFERENCES devices(building,id),
  FOREIGN KEY(building,roomId) REFERENCES rooms(building,id)
) STRICT;
CREATE TABLE IF NOT EXISTS incidents (
  id TEXT PRIMARY KEY, building TEXT NOT NULL, roomId TEXT NOT NULL,
  opened INTEGER NOT NULL, resolved INTEGER, acknowledgedBy TEXT REFERENCES accounts,
  FOREIGN KEY(building,roomId) REFERENCES rooms(building,id),
  UNIQUE(building,id)
) STRICT;
CREATE UNIQUE INDEX IF NOT EXISTS active ON incidents(roomId) WHERE resolved IS NULL;
CREATE INDEX IF NOT EXISTS history ON incidents(building,opened);
CREATE TABLE IF NOT EXISTS inbox (
  building TEXT NOT NULL, login TEXT NOT NULL, incident TEXT NOT NULL,
  PRIMARY KEY(login,building,incident),
  FOREIGN KEY(building,login) REFERENCES members(building,login) ON DELETE CASCADE,
  FOREIGN KEY(building,incident) REFERENCES incidents(building,id)
) STRICT;

CREATE TABLE IF NOT EXISTS sample_heads (
  node TEXT PRIMARY KEY REFERENCES devices(id), sampled INTEGER NOT NULL
) STRICT;
CREATE TABLE IF NOT EXISTS incident_peaks (
  incident TEXT PRIMARY KEY REFERENCES incidents(id),
  severity TEXT NOT NULL CHECK(severity IN ('warning','critical'))
) STRICT;
CREATE TABLE IF NOT EXISTS personal_receipts (
  building TEXT NOT NULL, login TEXT NOT NULL, incident TEXT NOT NULL, confirmed INTEGER NOT NULL,
  PRIMARY KEY(login,building,incident),
  FOREIGN KEY(login,building,incident) REFERENCES inbox(login,building,incident) ON DELETE CASCADE
) STRICT;
CREATE TABLE IF NOT EXISTS deliveries (
  building TEXT NOT NULL, login TEXT NOT NULL, incident TEXT NOT NULL,
  transition TEXT NOT NULL CHECK(transition IN ('open','resolved')),
  attempts INTEGER NOT NULL DEFAULT 0, due INTEGER NOT NULL, simulatedAt INTEGER,
  PRIMARY KEY(incident,login,transition),
  FOREIGN KEY(building,login) REFERENCES members(building,login) ON DELETE CASCADE,
  FOREIGN KEY(building,incident) REFERENCES incidents(building,id)
) STRICT;
CREATE INDEX IF NOT EXISTS pending_delivery ON deliveries(due) WHERE simulatedAt IS NULL;
