import { useEffect, useRef, useState, type FormEvent } from "react";

type Session = {
  session_key: number;
  year: number;
  meeting_name: string;
  meeting_key: number;
  session_name: string;
  is_cancelled: boolean;
  date_start: string;
};

export function ArchivePicker({ choose }: { choose: (id?: number) => void }) {
  const [rows, setRows] = useState<Session[]>([]);
  const [failed, setFailed] = useState(false);
  const [year, setYear] = useState(2025);
  const [meeting, setMeeting] = useState<number>();
  const [key, setKey] = useState<number>();
  useEffect(() => {
    const ctrl = new AbortController();
    fetch("/api/weekend/sessions", { signal: ctrl.signal })
      .then((r) => {
        if (!r.ok) throw Error();
        return r.json();
      })
      .then((data) => {
        if (!Array.isArray(data) || !data.length) throw Error();
        setRows(data);
      })
      .catch(() => {
        if (!ctrl.signal.aborted) setFailed(true);
      });
    return () => ctrl.abort();
  }, []);
  const rounds = rows.filter(
    (s) => s.year === year && s.session_name === "Race",
  );
  const gp = rounds.find((s) => s.meeting_key === meeting) ?? rounds[0];
  const options = rows.filter((s) => s.meeting_key === gp?.meeting_key);
  const session = options.find((s) => s.session_key === key) ?? gp;
  const id = session?.is_cancelled ? undefined : session?.session_key;
  useEffect(() => choose(id), [choose, id]);
  if (!session)
    return (
      <p role="status">
        {failed ? "Archive unavailable. Reload to retry." : "Loading weekends…"}
      </p>
    );
  return (
    <div className="wk-board wk-access">
      <div className="wk-fields">
        <label>
          Season
          <select
            aria-label="Season"
            value={year}
            onChange={(e) => setYear(+e.target.value)}
          >
            {[2025, 2024, 2023].map((y) => (
              <option key={y}>{y}</option>
            ))}
          </select>
        </label>
        <label>
          Grand Prix
          <select
            aria-label="Grand Prix"
            value={gp.meeting_key}
            onChange={(e) => setMeeting(+e.target.value)}
          >
            {rounds.map((s) => (
              <option key={s.meeting_key} value={s.meeting_key}>
                {s.meeting_name}
                {s.is_cancelled ? " · Cancelled" : ""}
              </option>
            ))}
          </select>
        </label>
        <label>
          Session
          <select
            aria-label="Session"
            disabled={gp.is_cancelled}
            value={session.session_key}
            onChange={(e) => setKey(+e.target.value)}
          >
            {options.map((s) => (
              <option key={s.session_key} value={s.session_key}>
                {s.session_name}
              </option>
            ))}
          </select>
        </label>
      </div>
      <p>
        {session.is_cancelled
          ? "Cancelled · No timing recorded"
          : new Date(session.date_start).toUTCString()}{" "}
        · OpenF1
      </p>
    </div>
  );
}

export function Access({
  connect,
  connected,
  notice,
}: {
  connect: (token: string) => void;
  connected: boolean;
  notice: string;
}) {
  const [login, setLogin] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const pending = useRef<AbortController | null>(null);
  useEffect(() => () => pending.current?.abort(), []);
  async function submit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    if (busy) return;
    const form = e.currentTarget;
    const fields = new FormData(form);
    form.reset();
    setError("");
    setBusy(true);
    const controller = new AbortController();
    pending.current = controller;
    const timeout = window.setTimeout(() => controller.abort(), 15000);
    try {
      if (!window.isSecureContext) throw Error();
      let token = String(fields.get("token") ?? "")
        .trim()
        .replace(/^Bearer +/i, "");
      if (login) {
        const response = await fetch("https://api.openf1.org/token", {
          method: "POST",
          body: new URLSearchParams({
            username: String(fields.get("username")).trim(),
            password: String(fields.get("password")),
          }),
          cache: "no-store",
          credentials: "omit",
          redirect: "error",
          referrerPolicy: "no-referrer",
          signal: controller.signal,
        });
        if (!response.ok) throw Error();
        token = (await response.json()).access_token;
      }
      if (
        typeof token !== "string" ||
        !/^[a-zA-Z0-9._~+/=-]{1,4096}$/.test(token)
      )
        throw Error();
      if (!controller.signal.aborted) connect(token);
    } catch {
      setError(
        "Could not sign in. Check your details or use a fresh OpenF1 access token over HTTPS.",
      );
    } finally {
      clearTimeout(timeout);
      setBusy(false);
    }
  }
  return (
    <div className="wk-board wk-access">
      <h2>OpenF1 · Personal access</h2>
      {connected ? (
        <>
          <p>
            Personal timing selected. Disconnect to clear access from this tab.
          </p>
          <button onClick={() => connect("")}>Disconnect</button>
        </>
      ) : (
        <>
          <p>
            Use a premium OpenF1 account. Your password goes directly to OpenF1.
            PitWall receives the temporary token with each timing request. We
            keep it in tab memory only.
          </p>
          <form onSubmit={submit} autoComplete="off">
            <div className="wk-fields">
              {login ? (
                <>
                  <label>
                    Username
                    <input
                      required
                      name="username"
                      autoComplete="off"
                      maxLength={254}
                    />
                  </label>
                  <label>
                    Password
                    <input
                      required
                      type="password"
                      name="password"
                      autoComplete="off"
                      maxLength={512}
                    />
                  </label>
                </>
              ) : (
                <label>
                  OpenF1 access token
                  <input
                    required
                    type="password"
                    name="token"
                    autoComplete="off"
                    maxLength={4103}
                  />
                </label>
              )}
              <button disabled={busy}>
                {busy ? "Connecting…" : "Connect OpenF1"}
              </button>
            </div>
          </form>
          <button
            className="wk-switch"
            disabled={busy}
            onClick={() => {
              setLogin(!login);
              setError("");
            }}
          >
            {login ? "Use access token" : "Use username and password"}
          </button>
          {(error || notice) && <p role="alert">{error || notice}</p>}
        </>
      )}
    </div>
  );
}
