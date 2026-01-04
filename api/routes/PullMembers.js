const { Router } = require("express");
const router = Router();
const axios = require("axios");

const { loadConfig, loadConfig2, saveConfig2 } = require('../utils/config');
const { getGuild } = require("../utils/discord");

async function getTokens({ code, refreshToken, grantType, redirectUri }) {
    const config = loadConfig();
    let body;
  
    if (grantType === "authorization_code") {
      if (!code) throw new Error("cod. de autorização não informado");
      body = `client_id=${config.clientid}&client_secret=${config.secret}&code=${code}&grant_type=authorization_code&redirect_uri=${redirectUri}&scope=identify`;
    } else if (grantType === "refresh_token") {
      if (!refreshToken) throw new Error("refresh token não informado");
      body = `client_id=${config.clientid}&client_secret=${config.secret}&refresh_token=${refreshToken}&grant_type=refresh_token&redirect_uri=${redirectUri}&scope=identify`;
    } else {
      throw new Error("grant inválido");
    }
  
    const response = await axios.post(
      "https://discord.com/api/oauth2/token",
      body,
      { headers: { "Content-Type": "application/x-www-form-urlencoded" } }
    );
    return response.data;
}

function getGuildId(req) {
  return (req.body && req.body.guildID) || req.query.guildID;
}

function getBaseUrl(config) {
  return String(config.url || "").trim().replace(/\/$/, "");
}

function logPullMembers(level, tag, message, extra) {
  const stamp = new Date().toISOString();
  const payload = extra ? ` | ${JSON.stringify(extra)}` : "";
  const prefix = `[PullMembers${tag ? `:${tag}` : ""}]`;
  if (level === "error") {
    console.error(`${stamp} ${prefix} ${message}${payload}`);
  } else if (level === "warn") {
    console.warn(`${stamp} ${prefix} ${message}${payload}`);
  } else {
    console.log(`${stamp} ${prefix} ${message}${payload}`);
  }
}

router.get("/guild", async (req, res) => {
  const config = loadConfig();

  const authHeader = req.headers.authorization;
  if (!authHeader || authHeader !== config.authorization) {
    return res.status(401).json({ status: 401, message: "token inválido" });
  }

  const guildID = getGuildId(req);
  if (!guildID) {
    return res.status(400).json({ status: 400, message: "guildID é obrigatório" });
  }

  const status = await getGuild(guildID, config.token);
  
  if (status === 200) {
    return res.status(200).json({ status: 200, message: guildID });
  } else {
    return res.status(400).json({ status: 400, message: guildID });
  }
});


router.post("/1", async (req, res) => {
    const config = loadConfig();
    const config2 = loadConfig2();
    const baseUrl = getBaseUrl(config);

    const authHeader = req.headers.authorization;
    if (!authHeader || authHeader !== config.authorization) {
        return res.status(401).json({ status: 401, message: "token inválido" });
    }

    const guildID = getGuildId(req);
    if (!guildID) {
        return res.status(400).json({ status: 400, message: "guildID é obrigatório" });
    }
    if (!baseUrl) {
        return res.status(400).json({ status: 400, message: "url nao configurada" });
    }
    
    let pulled = 0;
    let notPulled = 0;
    const userIds = Object.keys(config2);

    for (const userId of userIds) {
        const userData = config2[userId];
        try {
            const token = await getTokens({
                refreshToken: userData.refreshToken,
                grantType: "refresh_token",
                redirectUri: `${baseUrl}/auth/callback`
            });
            
            if (!token || !token.access_token || !token.refresh_token) {
                console.error(`Falha ao renovar token para o membro ${userId}`);
                notPulled++;
                continue;
            }
            
            config2[userId] = config2[userId] || {};
            config2[userId].acessToken = token.access_token;
            config2[userId].refreshToken = token.refresh_token;
            saveConfig2(config2);

            const access_token = token.access_token;
            const url = `https://discord.com/api/guilds/${guildID}/members/${userId}`;
            const payload = {
                access_token: access_token,
                roles: [],
                mute: false,
                deaf: false
            };
    
            const headers = {
                "Authorization": `Bot ${config.token}`,
                "Content-Type": "application/json"
            };
    
            await axios.put(url, payload, { headers });
            pulled++;
        } catch (error) {
            notPulled++;
        }
    }
    
    return res.status(200).json({
        status: 200,
        message: "processo de puxar membros concluído.",
        total: userIds.length,
        pulled,
        notPulled
    });
});

router.get("/2", async (req, res) => {
  const config = loadConfig();
  const usersData = loadConfig2();
  const baseUrl = getBaseUrl(config);

  const authHeader = req.headers.authorization;
  if (!authHeader || authHeader !== config.authorization) {
      return res.status(401).json({ status: 401, message: "token inválido" });
  }

  const guildID = getGuildId(req);
  if (!guildID) {
      return res.status(400).json({ status: 400, message: "guildID é obrigatório" });
  }
  if (!baseUrl) {
      return res.status(400).json({ status: 400, message: "url nao configurada" });
  }

  const requestId = `${Date.now().toString(36)}${Math.random().toString(36).slice(2, 6)}`;
  const tag = `${guildID}:${requestId}`;

  res.writeHead(200, {
    "Content-Type": "text/event-stream",
    "Cache-Control": "no-cache",
    "Connection": "keep-alive",
    "X-Accel-Buffering": "no"
  });
  if (typeof res.flushHeaders === "function") {
    res.flushHeaders();
  }

  let closed = false;
  let heartbeat = null;

  const markClosed = (reason, err) => {
    if (closed) return;
    closed = true;
    if (heartbeat) {
      clearInterval(heartbeat);
      heartbeat = null;
    }
    const detail = err ? (err.message || String(err)) : undefined;
    logPullMembers("warn", tag, `conexao encerrada (${reason})`, detail ? { detail } : undefined);
  };

  const safeWrite = (payload) => {
    if (closed || res.writableEnded || res.destroyed) {
      return false;
    }
    try {
      res.write(payload);
      return true;
    } catch (err) {
      markClosed("write_failed", err);
      return false;
    }
  };

  const sendEvent = (data) => safeWrite(`data: ${JSON.stringify(data)}\n\n`);
  const sendPing = () => safeWrite(": ping\n\n");

  req.on("close", () => markClosed("client_closed"));
  req.on("aborted", () => markClosed("client_aborted"));
  res.on("close", () => markClosed("response_closed"));
  res.on("error", (err) => markClosed("response_error", err));
  if (req.socket) {
    req.socket.setKeepAlive(true);
    req.socket.on("error", (err) => markClosed("socket_error", err));
  }

  const userIds = Object.keys(usersData);
  let processed = 0;
  logPullMembers("info", tag, "stream iniciado", { total: userIds.length });

  heartbeat = setInterval(() => {
    if (!sendPing()) {
      if (heartbeat) {
        clearInterval(heartbeat);
        heartbeat = null;
      }
    }
  }, 15000);

  for (const userId of userIds) {
    if (closed) {
      break;
    }
    const userData = usersData[userId];
    try {
      const token = await getTokens({
        refreshToken: userData.refreshToken,
        grantType: "refresh_token",
        redirectUri: `${baseUrl}/auth/callback`
      });

      if (!token.access_token || !token.refresh_token) {
        throw new Error("Token inválido na renovação");
      }

      usersData[userId] = usersData[userId] || {};
      usersData[userId].acessToken = token.access_token;
      usersData[userId].refreshToken = token.refresh_token;
      saveConfig2(usersData);

      const access_token = token.access_token;
      const url = `https://discord.com/api/guilds/${guildID}/members/${userId}`;
      const payload = {
        access_token: access_token,
        nick: userData.username,
        roles: [],
        mute: false,
        deaf: false
      };
      const headers = {
        "Authorization": `Bot ${config.token}`,
        "Content-Type": "application/json"
      };

      await axios.put(url, payload, { headers });

      if (!sendEvent({
        status: "valid",
        user: { id: userId, email: userData.email || "não informado" },
        message: `membro puxado com sucesso (${++processed}/${userIds.length})`
      })) {
        break;
      }
    } catch (error) {
      if (!sendEvent({
        status: "invalid",
        user: { id: userId },
        error: error.response?.data || error.message,
        message: `erro ao puxar o membro ${userId} (${++processed}/${userIds.length})`
      })) {
        break;
      }
    }

    await new Promise(resolve => setTimeout(resolve, 500));
  }

  if (!closed) {
    sendEvent({ message: "processo de puxar membros concluído" });
    res.end();
  }
  if (heartbeat) {
    clearInterval(heartbeat);
    heartbeat = null;
  }
  logPullMembers("info", tag, "stream finalizado", { processed, closed });
});

module.exports = router;
