const express = require("express");
const app = express();
app.get("/health", (_req, res) => res.json({ status: "ok" }));
app.get("/items/:id", (req, res) => res.json({ id: req.params.id }));
app.listen(Number(process.env.PORT || 3000), "0.0.0.0");
