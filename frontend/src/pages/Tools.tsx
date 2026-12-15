import { Boxes, Plug, Plus, Radar, Search, Trash2, Wand2 } from "lucide-react";
import { useEffect, useState } from "react";
import { useTranslation } from "react-i18next";
import { Link, useSearchParams } from "react-router-dom";
import { api, type ApiError, when, type Discovered, type Learned, type LearnedOp } from "../api";
import { Icon } from "../components/Icon";
import { Empty, Failed, Loading } from "../components/Status";
import { useLoad } from "../components/useLoad";
import { Topbar } from "../components/Topbar";
import { CodeReview, Libraries } from "../components/CodeTools";
import { McpServers } from "../components/McpServers";
import { Drawer, DrawerChoices } from "../components/Drawer";
import { OpPicker } from "../components/OpPicker";

/** Reusable tools: systems Agent Studio can use, requests for new ones, and connecting a new system from its contract. */
export function Tools() {
  const { t, i18n } = useTranslation();
  const [params] = useSearchParams();
  const need = params.get("need") || "";
  const back = params.get("design");
  const list = useLoad(api.tools);
  const rc = useLoad(api.recheck);
  const [checking, setChecking] = useState(false);
  const rcOf = Object.fromEntries((rc.data?.results ?? []).map((r) => [r.id, r]));
  const [start, setStart] = useState("");             // address handed over from Discover
  const [changing, setChanging] = useState<{ id: string; name: string; ops: string[] } | null>(null);   // a new version of a connected system
  async function remove(c: { id: string; name: string }) {
    if (!window.confirm(t("tools.removeConfirm", { name: c.name }))) return;
    try { await api.removeTool(c.id); list.reload(); }
    catch (e) {
      const m = (e as Error).message;
      if (m.includes("would lose") && window.confirm(m + "\n\n" + t("tools.removeAnyway"))) {
        try { await api.removeTool(c.id, true); list.reload(); } catch (e2) { setMsg((e2 as Error).message); }
      } else setMsg(m);
    }
  }
  async function changeCode(c: { id: string; name: string }) {
    const what = window.prompt(t("tools.changeAsk", { name: c.name }));
    if (!what?.trim()) return;
    setBusy(c.id); setMsg("");
    try { setMsg((await api.codeDraft(what.trim(), "", c.id)).text); list.reload(); } catch (e) { setMsg((e as Error).message); } finally { setBusy(null); }
  }
  const [found, setFound] = useState<Discovered[] | null>(null);
  const [looking, setLooking] = useState(false);
  async function discover() {
    setLooking(true); setMsg("");
    try { setFound((await api.discover()).systems); } catch (e) { setMsg((e as Error).message); } finally { setLooking(false); }
  }
  const [busy, setBusy] = useState<string | null>(null);
  type Stage = null | "choose" | "connect" | "discover" | "write" | "mcp";
  // the Add drawer; a need handed over from Create opens it at the form
  const [stage, setStage] = useState<Stage>(params.get("write") === "1" ? "write" : need ? "connect" : null);
  const [sysQ, setSysQ] = useState("");
  const [sysKind, setSysKind] = useState<"all" | "system" | "code" | "built_in">("all");
  type Sys = NonNullable<typeof list.data>["connected"][number];
  const kindOf = (c: Sys) => c.built_in ? "built_in" : c.kind === "code" ? "code" : "system";
  const shownSys = (list.data?.connected ?? []).filter((c) => (sysKind === "all" || kindOf(c) === sysKind)
    && `${c.name} ${c.id} ${c.purpose ?? ""}`.toLowerCase().includes(sysQ.toLowerCase().trim()));

  const [msg, setMsg] = useState("");
  const [ideas, setIdeas] = useState<{ tool: string; list: { kind: string; text: string }[] } | null>(null);
  async function showIdeas(tool: string) {
    if (ideas?.tool === tool) { setIdeas(null); return; }
    try { setIdeas({ tool, list: (await api.starters(tool)).ideas }); } catch (e) { setMsg((e as Error).message); }
  }
  async function decide(id: string, decision: "approve" | "reject", force = false) {
    setBusy(id); setMsg("");
    try {
      const r = await api.decideTool(id, decision, force);
      list.reload();
      if (r.status === "approved") void showIdeas(r.tool_id);   // a new system: offer agents that use it
    } catch (e) { setMsg((e as Error).message); } finally { setBusy(null); }
  }
  async function test(id: string) {
    setBusy(id); setMsg("");
    try { await api.testTool(id); list.reload(); } catch (e) { setMsg((e as Error).message); } finally { setBusy(null); }
  }

  const reqBlock = (waiting: boolean) => {
            const rows = list.data!.requests.filter((r) => (r.status === "draft") === waiting);
            if (!rows.length) return null;
            const body = (
              <div className="list">
                {rows.map((r) => (
                  <div className="row" key={r.id}>
                    <span className="chip"><Icon name="tools" /></span>
                    <span className="txt">
                      <b>{r.spec.name}</b>
                      <small>{(r.spec as { kind?: string }).kind === "code" ? t("code.writtenByAi") : r.spec.base_url} · {r.spec.operations.length} {t("tools.operations")} · {r.spec.requested_by}{r.spec.update_of ? ` · ${t("tools.newVersionOf", { id: r.spec.update_of })}` : ""}</small>
                      {(r.spec as { kind?: string }).kind === "code" && <CodeReview r={r} onChange={list.reload} />}
                      {r.spec.test && r.status === "draft" && (
                        <span className={`test-line ${r.spec.test.passed ? "ok" : "err"}`}>
                          {r.spec.test.passed ? t("tools.testPassed") : t("tools.testFailed")}: {r.spec.test.results.map((x) => `${x.summary} — ${x.detail}`).join(" · ")}
                        </span>
                      )}
                    </span>
                    <span className="meta">{when(r.updated_at, i18n.language)}</span>
                    <span className={`badge ${r.status === "approved" ? "ok" : r.status === "rejected" ? "err" : "warn"}`}>{t(`tools.status.${r.status}`)}</span>
                    {r.status === "draft" && (
                      <button className="btn" disabled={busy !== null} onClick={() => test(r.id)}>{busy === r.id ? t("tools.testing") : t("tools.test")}</button>
                    )}
                    {list.data!.can_approve && r.status === "draft" && (
                      <>
                        <button className="btn primary" disabled={busy !== null || !r.spec.test?.passed} title={r.spec.test?.passed ? undefined : t("tools.testFirst")}
                          onClick={() => decide(r.id, "approve")}>{t("appr.approve")}</button>
                        {!r.spec.test?.passed && <button className="btn ghost" disabled={busy !== null} onClick={() => decide(r.id, "approve", true)}>{t("tools.approveAnyway")}</button>}
                        <button className="btn ghost" disabled={busy !== null} onClick={() => decide(r.id, "reject")}>{t("appr.reject")}</button>
                      </>
                    )}
                  </div>
                ))}
              </div>
            );
            return waiting
              ? <section key="waiting" className="card" style={{ marginBottom: 24 }}><h2>{t("tools.waiting")} <small>{rows.length}</small></h2>{body}</section>
              : <details key="history" className="card tool-history"><summary><h2>{t("tools.history")} <small>{rows.length}</small></h2></summary>{body}</details>;
  };

  return (
    <>
      <Topbar title={<>{t("tools.title")}<small className="tech">{t("tech.tools")}</small></>} subtitle={t("tools.intro")}>
        <button className="btn primary" aria-haspopup="dialog" onClick={() => setStage("choose")}><Plus size={16} aria-hidden="true" />{t("tools.add")}</button>
      </Topbar>
      <McpServers canConnect={!!list.data?.can_approve} open={false} onClose={() => undefined} part="list" />
      {stage && (
        <Drawer title={stage === "choose" ? t("tools.addTitle") : changing ? t("tools.change") + ": " + changing.name : t(`tools.addWays.${stage}.title`)}
          subtitle={stage === "choose" ? undefined : need || undefined}
          onBack={stage !== "choose" && !changing ? () => setStage("choose") : undefined}
          onClose={() => { setStage(null); setChanging(null); }}>
          {stage === "choose" && (
            <DrawerChoices items={([["connect", Plug], ["discover", Radar], ["write", Wand2], ["mcp", Boxes]] as const).map(([k, Ico]) => ({
              key: k, icon: <Ico size={22} />, title: t(`tools.addWays.${k}.title`), text: t(`tools.addWays.${k}.text`) }))}
              onPick={(k: Exclude<Stage, null | "choose">) => { if (k === "connect") setStart(""); if (k === "discover") void discover(); setStage(k); }} />
          )}
          {stage === "connect" && <Connect embedded key={start + (changing?.id ?? "")} start={start} need={need} updateOf={changing?.id} keepName={changing?.name}
            preselect={changing?.ops} onDone={() => { setStage(null); setChanging(null); list.reload(); }} back={back} />}
          {stage === "write" && <WriteTool embedded need={need} onDone={() => { setStage(null); list.reload(); }} />}
          {stage === "mcp" && <McpServers canConnect={!!list.data?.can_approve} open onClose={() => setStage(null)} part="form" />}
          {stage === "discover" && (
            <div className="drawer-stage discover">
              <p className="help">{looking ? t("tools.discovering") : t("tools.discoverHow")}</p>
              {found && found.length === 0 && <Empty title={t("tools.discoverNoneTitle")} text={t("tools.discoverNoneText")} />}
              <div className="list">
                {(found ?? []).map((d) => {
                  const body = (<>
                    <span className="chip"><Icon name={d.found ? "catalog" : "database"} /></span>
                    <span className="txt">
                      <b>{d.found ? d.title : d.address}</b>
                      <small>{d.found ? `${d.address} · ${t("tools.reads", { n: d.reads })} · ${t("tools.changes", { n: d.changes })}` : d.detail}</small>
                    </span>
                  </>);
                  if (d.found && !d.connected?.length)   // the whole row connects it
                    return (<button type="button" className="row row-action" key={d.address} onClick={() => { setStart(d.address); setStage("connect"); }}>
                      {body}<span className="btn primary">{t("tools.makeTool")}</span></button>);
                  return (<div className="row" key={d.address}>{body}
                    {d.found && <span className="badge ok">{t("tools.alreadyConnected", { id: d.connected!.join(", ") })}</span>}</div>);
                })}
              </div>
            </div>
          )}
        </Drawer>
      )}
      {msg && <p className="notice err" role="alert">{msg}</p>}
      {list.loading && <Loading />}
      {list.error && <Failed message={list.error} retry={list.reload} />}
      {list.data && (
        <>
          {reqBlock(true)}
          <section className="card">
            <div className="sys-head">
              <h2>{t("tools.connected")} <small>{list.data.connected.length}</small></h2>
              {list.data.can_approve && (
                <button className="btn ghost" disabled={checking} title={t("recheck.hint", { h: rc.data?.every_hours ?? 24 })}
                  onClick={async () => { setChecking(true); try { await api.recheckNow(); rc.reload(); } finally { setChecking(false); } }}>
                  {checking ? t("recheck.checking") : t("recheck.now")}</button>
              )}
              {list.data.connected.length > 6 && (
                <div className="op-bar">
                  <label className="op-search">
                    <Search size={16} aria-hidden="true" />
                    <input className="input" type="search" value={sysQ} onChange={(e) => setSysQ(e.target.value)} placeholder={t("tools.searchSystems")} aria-label={t("tools.searchSystems")} />
                  </label>
                  <div className="seg" role="group" aria-label={t("ops.show")}>
                    {(["all", "system", "code", "built_in"] as const).map((k) => (
                      <button key={k} type="button" className={sysKind === k ? "active" : ""} aria-pressed={sysKind === k} onClick={() => setSysKind(k)}>
                        {t(`tools.kind.${k}`)} <small>{list.data!.connected.filter((c) => kindOf(c) === k || k === "all").length}</small>
                      </button>
                    ))}
                  </div>
                </div>
              )}
            </div>
            {list.data.connected.length === 0 && <Empty title={t("tools.noneTitle")} text={t("tools.noneText")} />}
            {list.data.connected.length > 0 && shownSys.length === 0 && <p className="op-empty">{t("ops.noMatch", { q: sysQ })}</p>}
            <div className="sys-grid">
              {shownSys.map((c) => (
                <article className="sys-tile" key={c.id}>
                  <header>
                    <span className="chip"><Icon name="database" /></span>
                    <b dir="auto" title={c.name}>{c.name}</b>
                    {c.test_system && <span className="badge">{t("create2.testSystem")}</span>}
                    <button className="btn ghost sys-ideas" onClick={() => showIdeas(c.id)} aria-expanded={ideas?.tool === c.id}>{t("tools.ideas")}</button>
                    {c.managed && <button className="btn ghost sys-ideas" disabled={busy === c.id} title={t("tools.changeHint")}
                      onClick={() => c.kind === "code" ? void changeCode(c)
                        : (setChanging({ id: c.id, name: c.name, ops: [...c.reads, ...c.changes] }), setStart(c.base_url || ""), setStage("connect"))}>
                      {busy === c.id ? t("code.writing") : t("tools.change")}</button>}
                    {c.managed && list.data!.can_approve && <button className="icon-btn danger" title={t("tools.remove")} aria-label={`${t("tools.remove")} ${c.name}`} onClick={() => remove(c)}><Trash2 size={16} /></button>}
                  </header>
                  <small>{c.kind === "code" ? `${t("code.writtenByAi")} · ` : ""}{c.built_in ? t("tools.builtIn") : `${t("tools.reads", { n: c.reads.length })} · ${t("tools.changes", { n: c.changes.length })}`}{c.version ? ` · v${c.version}` : ""}{c.risk_level ? ` · ${t(`code.risk.${c.risk_level}`)}` : ""}</small>
                  <small dir="auto">{c.used_by.length ? t("tools.usedBy", { list: c.used_by.map((a) => a.name).join(", ") }) : t("tools.unused")}</small>
                  {rcOf[c.id] && rcOf[c.id].status !== "ok" && rcOf[c.id].status !== "not_described" && (
                    <div className={`notice ${rcOf[c.id].status === "no_answer" ? "info" : "warn"}`}>
                      <span dir="auto">
                        {rcOf[c.id].status === "changed" && t("recheck.changed", { n: rcOf[c.id].gone.length, list: rcOf[c.id].gone.map((g) => g.call).join(", ") })}
                        {rcOf[c.id].status === "changed" && (rcOf[c.id].agents?.length ?? 0) > 0 && <> {t("recheck.agents", { list: rcOf[c.id].agents!.join(", ") })}</>}
                        {(rcOf[c.id].status === "no_answer" || rcOf[c.id].status === "unreachable") && t(`recheck.${rcOf[c.id].status}`)}
                      </span>
                    </div>
                  )}
                  {rcOf[c.id] && <small className="help">{t("recheck.last", { when: new Date(rcOf[c.id].checked_at).toLocaleString() })}</small>}
                  {c.sign_in && <SignIn tool={c.id} state={c.sign_in} onSaved={list.reload} />}
                  {c.sign_in && <MySignIn tool={c.id} state={c.sign_in} admin={!!list.data!.can_approve && !!c.managed} onSaved={list.reload} />}
                  {ideas?.tool === c.id && (
                    <div className="ideas">
                      <p className="help">{ideas.list.length ? t("tools.ideasLead", { name: c.name }) : t("tools.noIdeas")}</p>
                      {ideas.list.map((x) => (
                        <Link key={x.text} className="idea" to={`/create?idea=${encodeURIComponent(x.text)}`}>
                          <span dir="auto">{x.text}</span><b>{t("tools.useIdea")}</b>
                        </Link>
                      ))}
                    </div>
                  )}
                </article>
              ))}
            </div>
          </section>
          <Libraries canInstall={list.data.can_approve} />
          {reqBlock(false)}
        </>
      )}
    </>
  );
}

export function Connect({ need, onDone, back, start = "", updateOf, keepName, preselect, embedded }: { need: string; onDone: () => void; back: string | null; start?: string;
  updateOf?: string; keepName?: string; preselect?: string[]; embedded?: boolean }) {
  const frame = embedded ? "drawer-stage" : "card inner";   // inside a drawer: no card of its own
  const { t } = useTranslation();
  const [address, setAddress] = useState(start);
  const [what, setWhat] = useState(need);
  const [learned, setLearned] = useState<Learned | null>(null);
  const [picked, setPicked] = useState<Record<string, boolean>>({});
  const [name, setName] = useState("");
  const [purpose, setPurpose] = useState("");
  const [signIn, setSignIn] = useState<"none" | "ad_login" | "token">("none");
  const [account, setAccount] = useState("");
  const [password, setPassword] = useState("");
  const [trust, setTrust] = useState(false);
  const [signCheck, setSignCheck] = useState<{ ok: boolean; detail: string } | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [sent, setSent] = useState(false);
  const [canWrite, setCanWrite] = useState(false);   // no API description: the studio can write a tool for it
  const [written, setWritten] = useState("");

  useEffect(() => { if (start) void read(); }, []);  // eslint-disable-line react-hooks/exhaustive-deps

  async function read(e?: React.FormEvent) {
    e?.preventDefault();
    setBusy(true); setError(""); setCanWrite(false); setWritten("");
    try {
      const l = await api.learnTool(address, what, trust);
      setLearned(l);
      setName(l.title);
      setPurpose(l.description.slice(0, 300));
      setPicked(Object.fromEntries(l.operations.map((o) => [o.id, preselect ? preselect.includes(o.id) : o.matches_need])));
      if (keepName) setName(keepName);
      if (l.sign_in) setSignIn("ad_login");   // the system signs people in: ask for a user id and password here
    } catch (err) {
      setError((err as Error).message);
      setCanWrite(Boolean((err as ApiError).info?.can_write));
    } finally { setBusy(false); }
  }

  async function writeTool() {
    setBusy(true); setError("");
    try {
      const out = await api.codeDraft(what || t("tools.useSystem"), t("tools.writeDetails", { address }));
      setWritten(out.text); setCanWrite(false);
    } catch (err) { setError((err as Error).message); } finally { setBusy(false); }
  }

  async function trySign() {
    if (!learned) return;
    setBusy(true); setError(""); setSignCheck(null);
    try { setSignCheck(await api.trySignIn({ base_url: learned.base_url, login_path: learned.sign_in?.login_path || "", account, password, trust_cert: trust })); }
    catch (err) { setError((err as Error).message); } finally { setBusy(false); }
  }

  async function request() {
    if (!learned) return;
    setBusy(true); setError("");
    try {
      await api.requestTool({ name, purpose, base_url: learned.base_url, contract_url: learned.contract_url, sign_in: signIn, account,
        password: signIn === "ad_login" ? password : "", login_path: learned.sign_in?.login_path || "", trust_cert: trust,
        operations: learned.operations.filter((o) => picked[o.id]), ...(updateOf ? { update_of: updateOf } : {}) });
      setSent(true);
    } catch (err) { setError((err as Error).message); } finally { setBusy(false); }
  }

  if (sent) {
    return (
      <section className={frame} role="status" style={embedded ? undefined : { marginBottom: 24 }}>
        <h2>{t("tools.sentTitle")}</h2>
        <p>{t("tools.sentText")}</p>
        <div className="actions start">
          {back && <Link className="btn primary" to={`/create/${back}`}>{t("tools.backToAgent")}</Link>}
          <button className="btn" onClick={onDone}>{t("tools.close")}</button>
        </div>
      </section>
    );
  }

  const group = (kind: LearnedOp["kind"]) => learned!.operations.filter((o) => o.kind === kind);
  const count = learned ? learned.operations.filter((o) => picked[o.id]).length : 0;
  return (
    <section className={`${frame} connect`} style={embedded ? undefined : { marginBottom: 24 }}>
      {!embedded && <h2>{t("tools.connectTitle")}</h2>}
      <form onSubmit={read} className="grid cols-2">
        <div className="field">
          <label htmlFor="addr">{t("tools.address")}</label>
          <input id="addr" className="input" placeholder="http://server:8000" value={address} onChange={(e) => setAddress(e.target.value)} />
          <small className="help">{t("tools.addressHint")}</small>
          {(address.startsWith("https") || trust) && (
            <label className="toggle"><input type="checkbox" checked={trust} onChange={(e) => setTrust(e.target.checked)} /> {t("tools.trustCert")}</label>
          )}
        </div>
        <div className="field">
          <label htmlFor="need">{t("tools.need")}</label>
          <input id="need" className="input" value={what} onChange={(e) => setWhat(e.target.value)} />
        </div>
        <div className="actions start"><button className="btn primary" disabled={busy || address.length < 8}>{busy && !learned ? t("tools.reading") : t("tools.read")}</button></div>
      </form>
      {error && <p className="notice err" role="alert">{error}</p>}
      {canWrite && (
        <div className="actions start"><button className="btn primary" disabled={busy} onClick={writeTool}>
          {busy ? t("tools.writing") : t("tools.writeForIt")}</button></div>
      )}
      {written && <p className="notice" role="status">{written}</p>}
      {learned && (
        <>
          {learned.existing.length > 0 && (
            <p className="notice warn">{t("tools.existing", { list: learned.existing.map((x) => x.id).join(", ") })}</p>
          )}
          <p className="help">{t("tools.found", { title: learned.title, n: learned.operations.length })}</p>
          {group("change").length > 0 && <p className="help">{t("tools.changeOps")}</p>}
          <OpPicker ops={learned.operations} picked={picked} setPicked={setPicked} />
          <div className="grid cols-2">
            <div className="field"><label htmlFor="tname">{t("tools.name")}</label>
              <input id="tname" className="input" value={name} maxLength={60} onChange={(e) => setName(e.target.value)} /></div>
            <div className="field"><label htmlFor="tpurpose">{t("tools.purpose")}</label>
              <input id="tpurpose" className="input" value={purpose} maxLength={400} onChange={(e) => setPurpose(e.target.value)} /></div>
          </div>
          <fieldset><legend>{t("tools.signIn")}</legend>
            <div className="row-inline">
              {(["none", "ad_login", "token"] as const).map((s) => (
                <label key={s} className="radio"><input type="radio" name="signin" checked={signIn === s} onChange={() => setSignIn(s)} /> {t(`tools.signin.${s}`)}</label>
              ))}
            </div>
            {signIn === "ad_login" && (
              <div className="signin-row">
                <input className="input" placeholder={t("tools.account")} aria-label={t("tools.account")} autoComplete="off" dir="ltr"
                  value={account} onChange={(e) => { setAccount(e.target.value); setSignCheck(null); }} />
                <input className="input" type="password" placeholder={t("tools.password")} aria-label={t("tools.password")} autoComplete="new-password"
                  value={password} onChange={(e) => { setPassword(e.target.value); setSignCheck(null); }} />
                <button type="button" className="btn" disabled={busy || !account || !password} onClick={trySign}>{t("tools.trySignIn")}</button>
              </div>
            )}
            {signCheck && <span className={`test-line ${signCheck.ok ? "ok" : "err"}`} role="status">{signCheck.ok ? t("tools.signOk", { detail: signCheck.detail }) : t("tools.signBad", { detail: signCheck.detail })}</span>}
            {signIn === "ad_login" && <small className="help">{t("tools.passwordHint")}</small>}
            {signIn === "token" && <small className="help">{t("tools.secretHint")}</small>}
          </fieldset>
          <div className="actions start">
            <button className="btn primary" disabled={busy || !count || name.length < 2 || (signIn === "ad_login" && !signCheck?.ok)} onClick={request}>{t("tools.request", { n: count })}</button>
          </div>
        </>
      )}
    </section>
  );
}


/** "Write a tool": describe what it must do in plain words; Agent Studio writes the Python, lists its risks, tries it
 *  and puts it under "Waiting for a decision" for an administrator to read and approve. */
function WriteTool({ need, onDone, embedded }: { need: string; onDone: () => void; embedded?: boolean }) {
  const { t } = useTranslation();
  const [what, setWhat] = useState(need);
  const [details, setDetails] = useState("");
  const [busy, setBusy] = useState(false);
  const [said, setSaid] = useState("");
  const [err, setErr] = useState("");
  async function go(e: React.FormEvent) {
    e.preventDefault();
    setBusy(true); setErr(""); setSaid("");
    try { setSaid((await api.codeDraft(what.trim(), details.trim())).text); } catch (x) { setErr((x as Error).message); } finally { setBusy(false); }
  }
  return (
    <section className={embedded ? "drawer-stage" : "card inner"} style={embedded ? undefined : { marginBottom: 24 }}>
      {!embedded && <h2>{t("code.writeTitle")}</h2>}
      <p className="help">{t("code.writeLead")}</p>
      {said ? (
        <>
          <p className="notice info" role="status">{said}</p>
          <div className="actions start"><button className="btn primary" onClick={onDone}>{t("code.writeReview")}</button></div>
        </>
      ) : (
        <form onSubmit={go}>
          <div className="field">
            <label htmlFor="wt-need">{t("code.writeWhat")}</label>
            <textarea id="wt-need" className="input" rows={3} value={what} onChange={(e) => setWhat(e.target.value)} placeholder={t("code.writeExample")} required minLength={3} />
          </div>
          <div className="field">
            <label htmlFor="wt-details">{t("code.writeDetails")}</label>
            <input id="wt-details" className="input" value={details} onChange={(e) => setDetails(e.target.value)} placeholder={t("code.writeDetailsHint")} />
          </div>
          {err && <p className="notice err" role="alert">{err}</p>}
          <div className="actions start">
            <button className="btn primary" disabled={busy || what.trim().length < 3}>{busy ? t("code.writing") : t("code.writeGo")}</button>
            <button type="button" className="btn ghost" disabled={busy} onClick={onDone}>{t("mcps.cancel")}</button>
            {busy && <small className="help">{t("code.writeWait")}</small>}
          </div>
        </form>
      )}
    </section>
  );
}


/** A connected system's saved sign-in: who Agent Studio signs in as, a check that it still works, and updating it. */
function SignIn({ tool, state, onSaved }: { tool: string; state: { account: string; saved: boolean }; onSaved: () => void }) {
  const { t } = useTranslation();
  const [check, setCheck] = useState<{ ok: boolean; detail: string } | null>(null);
  const [edit, setEdit] = useState(!state.saved);
  const [account, setAccount] = useState(state.account);
  const [password, setPassword] = useState("");
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");

  async function run(fn: () => Promise<void>) {
    setBusy(true); setErr("");
    try { await fn(); } catch (e) { setErr((e as Error).message); } finally { setBusy(false); }
  }
  const status = !state.saved ? "warn" : check ? (check.ok ? "ok" : "err") : "";
  return (
    <div className="signin-box">
      <span className={`badge ${status}`}>
        {!state.saved ? t("tools.signMissing") : check ? (check.ok ? t("tools.signWorks") : t("tools.signBroken")) : t("tools.signSaved", { account: state.account })}
      </span>
      {state.saved && !edit && (
        <>
          <button className="btn ghost" disabled={busy} onClick={() => run(async () => setCheck(await api.checkSignIn(tool)))}>{busy ? t("tools.checking") : t("tools.checkSignIn")}</button>
          <button className="btn ghost" onClick={() => setEdit(true)}>{t("tools.updatePassword")}</button>
        </>
      )}
      {check && !check.ok && <small className="help err">{t("tools.signBrokenHint", { detail: check.detail })}</small>}
      {edit && (
        <div className="signin-row">
          <input className="input" dir="ltr" autoComplete="off" aria-label={t("tools.account")} placeholder={t("tools.account")} value={account} onChange={(e) => setAccount(e.target.value)} />
          <input className="input" type="password" autoComplete="new-password" aria-label={t("tools.password")} placeholder={t("tools.password")} value={password} onChange={(e) => setPassword(e.target.value)} />
          <button className="btn primary" disabled={busy || !account || !password}
            onClick={() => run(async () => { const r = await api.saveSignIn(tool, account, password); setCheck(r); setPassword(""); setEdit(false); onSaved(); })}>
            {busy ? t("tools.checking") : t("tools.saveSignIn")}</button>
          {state.saved && <button className="btn ghost" onClick={() => setEdit(false)}>{t("mcps.cancel")}</button>}
        </div>
      )}
      {err && <small className="help err" role="alert">{err}</small>}
    </div>
  );
}


/** The person's own sign-in to a system: agents they own then act as them there (their own rights, their own audit
 *  trail in that system). An administrator can require it for everyone, so the shared account is never used. */
function MySignIn({ tool, state, admin, onSaved }: { tool: string; state: { personal?: boolean; mine?: string | null }; admin: boolean; onSaved: () => void }) {
  const { t } = useTranslation();
  const [edit, setEdit] = useState(false);
  const [account, setAccount] = useState(state.mine || "");
  const [password, setPassword] = useState("");
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");
  async function save() {
    setBusy(true); setErr("");
    try { await api.saveMySignIn(tool, account, password); setPassword(""); setEdit(false); onSaved(); }
    catch (e) { setErr((e as Error).message); } finally { setBusy(false); }
  }
  return (
    <div className="signin-box mine">
      <span className={`badge ${state.mine ? "ok" : state.personal ? "warn" : ""}`}>
        {state.mine ? t("tools.mine.saved", { account: state.mine }) : state.personal ? t("tools.mine.required") : t("tools.mine.none")}
      </span>
      {!edit && <button className="btn ghost" onClick={() => setEdit(true)}>{state.mine ? t("tools.mine.update") : t("tools.mine.add")}</button>}
      {admin && (
        <label className="toggle"><input type="checkbox" checked={!!state.personal}
          onChange={async (e) => { try { await api.setPersonal(tool, e.target.checked); onSaved(); } catch (x) { setErr((x as Error).message); } }} />
          {t("tools.mine.requireAll")}</label>
      )}
      {edit && (
        <div className="signin-row">
          <input className="input" dir="ltr" autoComplete="username" aria-label={t("tools.account")} placeholder={t("tools.account")} value={account} onChange={(e) => setAccount(e.target.value)} />
          <input className="input" type="password" autoComplete="current-password" aria-label={t("tools.password")} placeholder={t("tools.password")} value={password} onChange={(e) => setPassword(e.target.value)} />
          <button className="btn primary" disabled={busy || !account || !password} onClick={save}>{busy ? t("tools.checking") : t("tools.saveSignIn")}</button>
          <button className="btn ghost" onClick={() => setEdit(false)}>{t("mcps.cancel")}</button>
        </div>
      )}
      {err && <small className="help err" role="alert">{err}</small>}
    </div>
  );
}
