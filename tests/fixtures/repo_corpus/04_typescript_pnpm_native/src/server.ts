import express from "express";
import bcrypt from "bcrypt";
import Redis from "ioredis";

const app = express();
const redis = new Redis(process.env.REDIS_URL || "redis://localhost:6379");

app.get("/health", (_req, res) => res.json({ status: "ok", redis: redis.status }));
app.get("/hash", async (_req, res) => res.json({ hash: await bcrypt.hash("x", 4) }));

app.listen(Number(process.env.PORT || 3000), "0.0.0.0");
