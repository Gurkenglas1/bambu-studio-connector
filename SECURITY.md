# Security

**Please do not report security problems as a public issue.** Use
[private reporting](https://github.com/Gurkenglas1/bambu-studio-connector/security/advisories/new) instead. English or
German. This is a hobby project, so an answer can take some days. Only the latest release is maintained.

Of special interest: any way to start or control a printer although the switch is off, to get around the confirmation
window or the locked settings, or to read the access code.

## Protect your printer

- The LAN access code gives control over your printer. Never post it. If it became public, renew it at the printer.
- Do not make the printer reachable from the internet.
- In the extension settings the access code is marked as sensitive. In `claude_desktop_config.json` it is plain text.
- The connector talks to Bambu Studio on your PC and to the printer address you enter. It has no telemetry. What the
  tools return goes to Claude, including camera images you ask for.

---

**Deutsch:** Sicherheitsprobleme bitte nicht öffentlich melden, sondern über den Link oben. Den Zugangscode nie
veröffentlichen. Ist er doch bekannt geworden, am Drucker erneuern. Den Drucker nicht aus dem Internet erreichbar machen.
