// Sends one plain email through Gmail. Only what the alerts need.
import { connect } from "cloudflare:sockets";

const clean = (s) => String(s).replace(/[\r\n]+/g, " ");
const b64 = (s) => btoa(String.fromCharCode(...new TextEncoder().encode(s)));

export async function sendMail(env, subject, body) {
  const user = (env.GMAIL_ADDRESS || "").trim();
  const pass = (env.GMAIL_APP_PASSWORD || "").replace(/\s/g, "");
  const to = (env.ALERT_TO || user).split(",").map((a) => a.trim()).filter(Boolean);
  if (!user || !pass) throw new Error("Email is not set up yet.");
  const local = env.SMTP_HOST === "127.0.0.1"; // tests only
  const socket = connect({ hostname: local ? env.SMTP_HOST : "smtp.gmail.com", port: local ? Number(env.SMTP_PORT) : 465 },
    { secureTransport: local ? "off" : "on" });
  const timer = setTimeout(() => socket.close().catch(() => {}), 15000);
  const reader = socket.readable.getReader();
  const writer = socket.writable.getWriter();
  const enc = new TextEncoder(), dec = new TextDecoder();
  let buffer = "";
  const reply = async (want) => {
    for (;;) {
      const m = buffer.match(/^(?:\d{3}-[^\n]*\n)*(\d{3})(?: [^\n]*)?\n/);
      if (m) {
        buffer = buffer.slice(m[0].length);
        if (m[1][0] !== want) throw new Error(`Gmail refused the email (${m[1]}).`);
        return;
      }
      const { value, done } = await reader.read();
      if (done) throw new Error("Gmail closed the connection.");
      buffer += dec.decode(value, { stream: true });
    }
  };
  const say = async (line, want) => { await writer.write(enc.encode(line + "\r\n")); await reply(want); };
  try {
    await reply("2");
    await say("EHLO booking-desk", "2");
    await say(`AUTH PLAIN ${b64(`\0${user}\0${pass}`)}`, "2");
    await say(`MAIL FROM:<${clean(user)}>`, "2");
    for (const a of to) await say(`RCPT TO:<${clean(a)}>`, "2");
    await say("DATA", "3");
    await say([
      `From: Booking desk <${clean(user)}>`, `To: ${clean(to.join(", "))}`,
      `Subject: =?UTF-8?B?${b64(clean(subject))}?=`, `Date: ${new Date().toUTCString()}`,
      `Message-ID: <${crypto.randomUUID()}@booking-desk>`,
      "MIME-Version: 1.0", "Content-Type: text/plain; charset=utf-8", "Content-Transfer-Encoding: base64", "",
      b64(body).replace(/.{76}/g, "$&\r\n"), ".",
    ].join("\r\n"), "2");
    await writer.write(enc.encode("QUIT\r\n"));
  } finally {
    clearTimeout(timer);
    await socket.close().catch(() => {});
  }
}
