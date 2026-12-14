export const config = {
  api: {
    bodyParser: false,
  },
};

async function readRawBody(req) {
  const chunks = [];
  for await (const chunk of req) {
    chunks.push(typeof chunk === "string" ? Buffer.from(chunk) : chunk);
  }
  return Buffer.concat(chunks);
}

export default async function handler(req, res) {
  const baseUrl = (process.env.VITE_API_BASE_URL || "").replace(/\/+$/, "");
  if (!baseUrl) {
    res.status(503).json({
      jsonrpc: "2.0",
      id: null,
      error: { code: -32000, message: "Backend URL (VITE_API_BASE_URL) is not configured." },
    });
    return;
  }

  const targetUrl = `${baseUrl}/mcp`;
  const headers = {};
  for (const key of ["accept", "content-type", "authorization", "x-api-key", "mcp-session-id"]) {
    if (req.headers[key]) {
      headers[key] = req.headers[key];
    }
  }

  const method = (req.method || "POST").toUpperCase();
  const init = { method, headers };
  if (method !== "GET" && method !== "HEAD" && method !== "DELETE") {
    init.body = await readRawBody(req);
  }

  try {
    const upstream = await fetch(targetUrl, init);
    const contentType = upstream.headers.get("content-type");
    const sessionId = upstream.headers.get("mcp-session-id");
    if (contentType) res.setHeader("Content-Type", contentType);
    if (sessionId) res.setHeader("Mcp-Session-Id", sessionId);

    const buf = Buffer.from(await upstream.arrayBuffer());
    res.status(upstream.status).send(buf);
  } catch (err) {
    res.status(502).json({
      jsonrpc: "2.0",
      id: null,
      error: {
        code: -32000,
        message: err instanceof Error ? err.message : "Failed to reach backend MCP server.",
      },
    });
  }
}

