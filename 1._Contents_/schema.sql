-- SQL schema for PeerTutor Swap App

-- Drop existing tables if they exist. Note: In production use migrations
-- instead of unconditional drops to preserve data across upgrades.
DROP TABLE IF EXISTS matches;
DROP TABLE IF EXISTS offers;
DROP TABLE IF EXISTS users;

-- Users table: stores credentials and skills offered/wanted as JSON strings.
CREATE TABLE users (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    username TEXT UNIQUE NOT NULL,
    password TEXT NOT NULL,
    skills_offered TEXT,
    skills_wanted TEXT,
    -- New column to store a user's preferred contact information (email or phone)
    contact TEXT
);

-- Offers table: stores open and matched offers. Each offer is associated
-- with a user and records the offered skill, desired skill, number of
-- hours, status and creation timestamp.
CREATE TABLE offers (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL,
    skill_offered TEXT NOT NULL,
    skill_wanted TEXT NOT NULL,
    hours INTEGER NOT NULL,
    status TEXT NOT NULL,
    created_at TEXT NOT NULL,
    FOREIGN KEY (user_id) REFERENCES users(id)
);

-- Matches table: records successful matches between two offers along with
-- the timestamp of the match. Both offers should subsequently have
-- status = 'matched'.
CREATE TABLE matches (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    offer1_id INTEGER NOT NULL,
    offer2_id INTEGER NOT NULL,
    created_at TEXT NOT NULL,
    -- Flags indicating whether each user has accepted this match (0 = pending, 1 = accepted)
    accepted1 INTEGER NOT NULL DEFAULT 0,
    accepted2 INTEGER NOT NULL DEFAULT 0,
    -- When declined is set to 1 the match is considered cancelled and should not be shown
    declined INTEGER NOT NULL DEFAULT 0,
    FOREIGN KEY (offer1_id) REFERENCES offers(id),
    FOREIGN KEY (offer2_id) REFERENCES offers(id)
);