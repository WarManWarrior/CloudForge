"use strict";

const crypto = require("crypto");
const express = require("express");

const app = express();
app.use(express.json());

const APP_ENV = process.env.APP_ENV || "sprint1-validation";

function buildMatrix(rows, cols) {
  const matrix = [];
  for (let i = 0; i < rows; i += 1) {
    const row = [];
    for (let j = 0; j < cols; j += 1) {
      row.push((i * 31 + j * 17) % 997);
    }
    matrix.push(row);
  }
  return matrix;
}

function hashRounds(seed, rounds) {
  let digest = Buffer.from(seed);
  for (let i = 0; i < rounds; i += 1) {
    digest = crypto.createHash("sha256").update(digest).digest();
  }
  return digest.toString("hex");
}

function aggregateBuffer(sizeBytes) {
  const buf = Buffer.alloc(sizeBytes);
  const step = 4096;
  let checksum = 0;
  for (let idx = 0; idx < sizeBytes; idx += step) {
    buf[idx] = Math.floor(idx / step) % 251;
    checksum += buf[idx];
  }
  return { bytes: buf.length, checksum };
}

app.get("/health", (req, res) => {
  res.json({ status: "ok", env: APP_ENV });
});

app.get("/static-info", (req, res) => {
  res.json({ service: "express-corpus", tierCount: 10, version: "1.0.0" });
});

app.post("/echo-validate", (req, res) => {
  const message = String((req.body && req.body.message) || "").trim();
  const count = Number((req.body && req.body.count) || 1);
  res.json({ echo: message, count });
});

app.get("/json-transform-sm", (req, res) => {
  const items = [];
  for (let i = 0; i < 60; i += 1) {
    items.push({ id: i, val: i * 2 });
  }
  const encoded = JSON.stringify(items);
  res.json({ count: items.length, payload_len: encoded.length });
});

app.get("/json-matrix-md", (req, res) => {
  const matrix = buildMatrix(35, 35);
  const encoded = JSON.stringify(matrix);
  res.json({ rows: matrix.length, payload_len: encoded.length });
});

app.get("/json-matrix-lg", (req, res) => {
  const matrix = buildMatrix(90, 90);
  const encoded = JSON.stringify(matrix);
  res.json({ rows: matrix.length, payload_len: encoded.length });
});

app.get("/crypto-hash-light", (req, res) => {
  res.json({ digest: hashRounds("cloudforge-light", 250) });
});

app.get("/crypto-pbkdf2-heavy", (req, res) => {
  const derived = crypto.pbkdf2Sync(
    "cloudforge-sprint1-secret",
    "cloudforge-salt",
    20000,
    32,
    "sha256"
  );
  res.json({ derived: derived.toString("hex") });
});

app.get("/buffer-alloc-md", (req, res) => {
  res.json(aggregateBuffer(2 * 1024 * 1024));
});

app.get("/buffer-alloc-lg", (req, res) => {
  const summary = aggregateBuffer(8 * 1024 * 1024);
  const chunks = [];
  for (let i = 0; i < 1000; i += 1) {
    chunks.push(summary.checksum + i);
  }
  const encoded = JSON.stringify({ summary, sample_len: chunks.length });
  res.json({ summary, encoded_len: encoded.length });
});

const port = Number(process.env.PORT || 3000);
app.listen(port, "0.0.0.0", () => {
  console.log(`Express corpus listening on ${port}`);
});
