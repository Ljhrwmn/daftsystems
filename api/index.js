const discordOauth = require("discord-oauth2");
const oauth = new discordOauth();
const express = require("express");
const crypto = require("crypto");
const fs = require("fs");
const path = require('path');
const rateLimit = require("express-rate-limit");
const os = require("os");

const verifyKeyLimiter = rateLimit({
    windowMs: 3 * 60 * 1000,
    max: 15,
    message: {
        status: 429,
        message: "Muitas requisições. Por favor, tente novamente mais tarde."
    },
    headers: true
});

const { loadConfig, saveConfig, loadConfig2 } = require('./utils/config');

const app = express();
const port = Number(process.env.PORT) || 80;

// config: obter, salvar e gerar Key
function generateKey() {
    return crypto.randomBytes(32).toString("hex");
}

function obterKey() {
    const config = loadConfig();

    if (!config.authorization) {
        config.authorization = generateKey();
        saveConfig(config);
    }

    return config.authorization;
}


// api

app.use(express.json());

app.get("/", (req, res) => {
    res.status(200).json({ status: 200, message: "DaftShoreAPI_Website" });
});

app.get("/members", (req, res) => {
    try {
        const authHeader = req.headers.authorization;

        if (!authHeader || authHeader !== obterKey()) {
            return res.status(401).json({ status: 401, message: "token inválido" });
        }

        const db = loadConfig2();

        if (!db || (typeof db !== 'object' && !Array.isArray(db))) {
            return res.status(500).json({
                status: 500,
                message: "faltam informacoes"
            });
        }

        const memberCount = Array.isArray(db) ? db.length : Object.keys(db).length;

        return res.status(200).json({
            status: 200,
            message: memberCount
        });

    } catch (error) {
        return res.status(500).json({
            status: 500,
            message: "internal error",
            error: error.message
        });
    }
});

app.get("/verifyKey", verifyKeyLimiter, (req, res) => {
    try {
        const authHeader = req.headers.authorization;

        if (!authHeader || authHeader !== obterKey()) {
            return res.status(401).json({ status: 401, message: "token inválido" });
        }

        return res.status(200).json({
            status: 200,
            message: "token válido"
        });

    } catch (error) {
        return res.status(500).json({
            status: 500,
            message: "internal error",
            error: error.message
        });
    }
});

const loginRoutes = require("./routes/Login");
const configRoutes = require("./routes/Config");
const responseRoutes = require("./routes/Response");
const pullMembers = require("./routes/PullMembers")

app.use("/login", loginRoutes);
app.use("/config", configRoutes);
app.use("/auth", responseRoutes);
app.use("/pullmembers", pullMembers);

// start

function normalizeBaseUrl(url, portValue) {
    const cleanUrl = String(url || "").trim();
    if (cleanUrl) {
        return cleanUrl.replace(/\/$/, "");
    }
    return `http://localhost:${portValue}`;
}

function statusLabel(value, okText = "OK", missingText = "MISSING") {
    const green = "\x1b[32m";
    const yellow = "\x1b[33m";
    const reset = "\x1b[0m";
    return value ? `${green}${okText}${reset}` : `${yellow}${missingText}${reset}`;
}

function maskValue(value, visible = 6) {
    if (value === null || value === undefined) return "";
    const text = String(value);
    if (text.length <= visible) return text;
    return `${text.slice(0, visible)}...`;
}

function renderPanel() {
    const config = loadConfig();
    const usersDb = loadConfig2();
    const userCount = Array.isArray(usersDb) ? usersDb.length : Object.keys(usersDb || {}).length;
    const key = obterKey();
    const baseUrl = normalizeBaseUrl(config.url, port);
    const callbackUrl = `${baseUrl}/auth/callback`;

    const cyan = "\x1b[36m";
    const gray = "\x1b[90m";
    const reset = "\x1b[0m";

    console.clear();
    console.log(`${cyan}   .___.__. __..___  .__..  ..___..  .${reset}`);
    console.log(`${cyan}   [__ [__](__ [__   [__]|  |  |  |__|${reset}`);
    console.log(`${cyan}   [___|  |.__)[___  |  ||__|  |  |  |${reset}`);
    console.log(`${cyan}           Developed by assett dev${reset}`);
    console.log("");
    console.log(`${gray}Ambiente:${reset} ${process.env.NODE_ENV || "production"} | ${gray}Host:${reset} ${os.hostname()} | ${gray}Porta:${reset} ${port}`);
    console.log(`${gray}PID:${reset} ${process.pid} | ${gray}Usuarios registrados:${reset} ${userCount}`);
    console.log("");
    console.log(`${gray}Base URL:${reset} ${baseUrl}`);
    console.log(`${gray}OAuth callback:${reset} ${callbackUrl}`);
    console.log(`${gray}Login URL:${reset} ${baseUrl}/login`);
    console.log("");
    console.log(`${gray}Config:${reset}`);
    console.log(`  - clientid: ${statusLabel(config.clientid)} ${maskValue(config.clientid, 8)}`);
    console.log(`  - secret: ${statusLabel(config.secret)}`);
    console.log(`  - url: ${statusLabel(config.url)} ${config.url || ""}`);
    console.log(`  - guild_id: ${statusLabel(config.guild_id)} ${maskValue(config.guild_id, 8)}`);
    console.log(`  - role: ${statusLabel(config.role)} ${maskValue(config.role, 8)}`);
    console.log(`  - token: ${statusLabel(config.token)}`);
    console.log("");
    console.log(`${gray}Endpoints:${reset}`);
    console.log(`  - GET  ${baseUrl}/`);
    console.log(`  - GET  ${baseUrl}/login`);
    console.log(`  - POST ${baseUrl}/config`);
    console.log(`  - GET  ${baseUrl}/members`);
    console.log(`  - GET  ${baseUrl}/verifyKey`);
    console.log(`  - GET  ${baseUrl}/auth/callback`);
    console.log(`  - GET  ${baseUrl}/pullmembers/guild`);
    console.log(`  - POST ${baseUrl}/pullmembers/1`);
    console.log(`  - GET  ${baseUrl}/pullmembers/2`);
    console.log("");
    console.log(`${gray}Chave de acesso:${reset} ${key}`);
}

app.listen(port, () => {
    renderPanel();
});
