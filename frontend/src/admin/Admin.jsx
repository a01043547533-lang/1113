// 관리자 화면. 로그인 → 글 목록 / 글 쓰기·고치기 / 방문 통계·현황 / 관리자.
// 화면 전환은 상태(view)로만 한다(주소가 바뀌지 않는다).
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { renderMarkdown } from "../shared/markdown.js";
import * as api from "./api.js";

const DRAFT_KEY = "jm_admin_draft";
// 글 상태 이름. review 는 자동으로 쓴 글(검토 대기, 공개 안 됨)
const STATUS_LABEL = { published: "공개", review: "검토 대기", draft: "임시" };
const MARK = "〔출처 확인 필요〕";
const EMPTY = { slug: "", title: "", description: "", body_md: "", status: "draft", sort_order: 99, cta_label: "", cta_url: "", ever_published: false };
const DEPLOY_NOTE = {
  requested: { tone: "ok", text: "저장했습니다. 1~2분 뒤 사이트에 반영됩니다." },
  failed: { tone: "warn", text: "저장은 됐지만 사이트 반영 요청에 실패했습니다. 글 목록의 ‘사이트에 다시 반영’ 단추를 눌러 주세요." },
  no_hook: { tone: "warn", text: "저장했습니다. 다만 배포 훅이 없어 사이트에 자동으로 반영되지 않습니다(현황 화면 참고)." },
  not_needed: { tone: "ok", text: "저장했습니다." },
};
// 공개 페이지를 만드는 빌드 스크립트와 같은 함수(본문의 HTML 은 실행되지 않고 글자로 보인다)
const preview = renderMarkdown;

const fmtDate = (iso) => (iso ? new Date(iso).toLocaleString("ko-KR", { month: "long", day: "numeric", hour: "2-digit", minute: "2-digit" }) : "없음");
const fmtStay = (s) => (!s ? "–" : s < 60 ? `${s}초` : `${Math.floor(s / 60)}분 ${s % 60 ? `${s % 60}초` : ""}`.trim());
const fmtDay = (d) => { const [, m, day] = d.split("-").map(Number); return `${m}월 ${day}일`; };
const pageName = (p) => (p === "/" ? "첫 화면" : p === "/guide/" ? "가이드 목록" : p);

export default function Admin() {
  const [who, setWho] = useState(undefined);      // undefined: 확인 중, null: 로그인 안 됨, {email, role}
  const [expired, setExpired] = useState(false);  // 쓰는 도중 로그인이 풀림 → 화면은 그대로 두고 로그인 창만 덮는다
  const [view, setView] = useState("guides");
  const [editing, setEditing] = useState(null);   // 고치는 글의 주소(새 글이면 "")
  const [notice, setNotice] = useState(null);
  const retry = useRef(null);

  // API 를 부르는 모든 곳이 이것을 거친다: 로그인이 풀렸으면 로그인 창을 띄우고, 로그인한 뒤 하던 일을 이어서 한다
  const run = useCallback(async (fn) => {
    try {
      return await fn();
    } catch (err) {
      if (err instanceof api.AuthError) {
        return new Promise((resolve, reject) => {
          retry.current = () => run(fn).then(resolve, reject);
          setExpired(true);
        });
      }
      throw err;
    }
  }, []);

  useEffect(() => {
    api.me().then(setWho).catch((err) => {
      setWho(null);
      if (!(err instanceof api.AuthError)) setNotice({ tone: "bad", text: err.message });
    });
  }, []);

  const afterLogin = (account) => {
    setWho(account);
    setExpired(false);
    setNotice(null);
    const again = retry.current;
    retry.current = null;
    if (again) again();
  };

  // 화면을 옮긴다. note 를 주면 옮겨 간 화면 위에 그 알림을 보여 준다(안 주면 앞 화면의 알림을 지운다)
  const go = (next, slug = null, note = null) => { setNotice(note); setEditing(slug); setView(next); };

  if (who === undefined) return <main className="a-wrap"><p className="a-muted" role="status">확인하는 중입니다…</p></main>;
  if (who === null) return <main className="a-wrap a-narrow"><Notice notice={notice} /><Login onDone={afterLogin} /></main>;

  const tabs = [["guides", "글"], ["stats", "방문 통계"], ["admins", who.role === "owner" ? "관리자" : "내 비밀번호"]];
  return (
    <>
      <header className="a-top">
        <div className="a-wrap a-top-in">
          <strong className="a-brand">재취업 길잡이 <span>관리자</span></strong>
          <nav aria-label="관리자 메뉴">
            {tabs.map(([key, label]) => (
              <button key={key} type="button" className={view === key || (key === "guides" && view === "edit") ? "on" : ""} onClick={() => go(key)}>{label}</button>
            ))}
          </nav>
          <div className="a-user">
            <span className="a-muted">{who.email}</span>
            <a href="/" target="_blank" rel="noreferrer">사이트 보기</a>
            <button type="button" className="a-link" onClick={() => api.logout().finally(() => { sessionStorage.removeItem(DRAFT_KEY); setWho(null); })}>나가기</button>
          </div>
        </div>
      </header>
      <main className="a-wrap">
        <Notice notice={notice} onClose={() => setNotice(null)} />
        {view === "guides" && <Guides run={run} go={go} setNotice={setNotice} />}
        {view === "edit" && <Editor key={editing} slug={editing} run={run} go={go} setNotice={setNotice} />}
        {view === "stats" && <Stats run={run} />}
        {view === "admins" && <Admins run={run} who={who} setNotice={setNotice} />}
      </main>
      {expired && (
        <div className="a-overlay" role="dialog" aria-modal="true" aria-label="다시 로그인">
          <div className="a-card a-narrow">
            <p className="a-warn">로그인 시간이 지났습니다. 쓰던 내용은 그대로 있습니다. 다시 로그인하면 이어서 진행합니다.</p>
            <Login onDone={afterLogin} />
          </div>
        </div>
      )}
    </>
  );
}

function Notice({ notice, onClose }) {
  if (!notice) return null;
  return (
    <p className={`a-note ${notice.tone}`} role={notice.tone === "ok" ? "status" : "alert"}>
      <span>{notice.text}</span>
      {onClose && <button type="button" className="a-link" onClick={onClose}>닫기</button>}
    </p>
  );
}

function Login({ onDone }) {
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const submit = async (e) => {
    e.preventDefault();
    setBusy(true);
    setError("");
    try {
      onDone(await api.login(email, password));
    } catch (err) {
      setError(err.message);
    } finally {
      setBusy(false);
    }
  };
  return (
    <form className="a-card a-form" onSubmit={submit}>
      <h1>관리자 로그인</h1>
      <label>이메일
        <input type="email" autoComplete="username" required value={email} onChange={(e) => setEmail(e.target.value)} />
      </label>
      <label>비밀번호
        <input type="password" autoComplete="current-password" required value={password} onChange={(e) => setPassword(e.target.value)} />
      </label>
      {error && <p className="a-error" role="alert">{error}</p>}
      <button type="submit" className="a-btn primary" disabled={busy}>{busy ? "확인하는 중…" : "로그인"}</button>
    </form>
  );
}

// 목록을 불러오는 공통 틀: 불러오는 중 / 실패(다시 시도) / 성공
function useLoad(run, loader, deps = []) {
  const [state, setState] = useState({ loading: true });
  const reload = useCallback(() => {
    setState((s) => ({ ...s, loading: true, error: null }));
    run(loader).then((data) => setState({ data }), (err) => setState({ error: err.message }));
  }, deps); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(reload, [reload]);
  return { ...state, reload };
}

function Loading({ state }) {
  if (state.error) return <p className="a-note bad" role="alert"><span>{state.error}</span><button type="button" className="a-link" onClick={state.reload}>다시 불러오기</button></p>;
  if (state.loading && !state.data) return <p className="a-muted" role="status">불러오는 중입니다…</p>;
  return null;
}

function Guides({ run, go, setNotice }) {
  const list = useLoad(run, api.listGuides);
  const [busy, setBusy] = useState(false);
  const republish = async () => {
    setBusy(true);
    try {
      const { deploy } = await run(api.publish);
      setNotice(deploy === "requested" ? { tone: "ok", text: "반영을 요청했습니다. 1~2분 뒤 사이트에 나타납니다." } : DEPLOY_NOTE[deploy]);
    } catch (err) {
      setNotice({ tone: "bad", text: err.message });
    } finally {
      setBusy(false);
    }
  };
  const items = list.data || [];
  return (
    <section>
      <div className="a-head">
        <h1>가이드</h1>
        <div className="a-actions">
          <button type="button" className="a-btn" onClick={republish} disabled={busy}>{busy ? "요청하는 중…" : "사이트에 다시 반영"}</button>
          <button type="button" className="a-btn primary" onClick={() => go("edit", "")}>새 글 쓰기</button>
        </div>
      </div>
      <Loading state={list} />
      {list.data && !items.length && <p className="a-empty">아직 글이 없습니다. ‘새 글 쓰기’로 첫 글을 써 보세요.</p>}
      {items.length > 0 && (
        <div className="a-table-wrap">
          <table className="a-table">
            <thead><tr><th>제목</th><th>상태</th><th>고친 때</th><th><span className="a-sr">할 일</span></th></tr></thead>
            <tbody>
              {items.map((g) => (
                <tr key={g.slug}>
                  <td><button type="button" className="a-link a-title" onClick={() => go("edit", g.slug)}>{g.title || "(제목 없음)"}</button><span className="a-sub">/guide/{g.slug}/</span></td>
                  <td><span className={`a-tag ${g.status}`}>{STATUS_LABEL[g.status] || "임시"}</span></td>
                  <td className="a-nowrap">{fmtDate(g.saved_at)}</td>
                  <td className="a-nowrap">{g.status === "published" && <a href={`/guide/${g.slug}/`} target="_blank" rel="noreferrer">사이트에서 보기</a>}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </section>
  );
}

function Editor({ slug, run, go, setNotice }) {
  const isNew = slug === "";
  const [guide, setGuide] = useState(null);
  const [saved, setSaved] = useState(null);       // 서버에 있는 상태(없으면 새 글)
  const [error, setError] = useState("");
  const [busy, setBusy] = useState("");
  const [alt, setAlt] = useState("");
  const bodyRef = useRef(null);
  const fileRef = useRef(null);

  useEffect(() => {
    // 쓰다 만 내용이 남아 있으면(새로 고침·로그인 만료) 그것부터 보여 준다
    let draft = null;
    try { draft = JSON.parse(sessionStorage.getItem(DRAFT_KEY) || "null"); } catch { /* 깨진 값은 버린다 */ }
    const mine = draft && draft.for === slug ? draft.guide : null;
    if (isNew) { setGuide(mine || EMPTY); return; }
    run(() => api.getGuide(slug)).then((g) => { setSaved(g); setGuide(mine || g); }, (err) => setError(err.message));
  }, [slug]); // eslint-disable-line react-hooks/exhaustive-deps

  useEffect(() => {
    if (guide) sessionStorage.setItem(DRAFT_KEY, JSON.stringify({ for: slug, guide }));
  }, [guide, slug]);

  const html = useMemo(() => preview(guide?.body_md), [guide?.body_md]);
  if (error && !guide) return <p className="a-note bad" role="alert"><span>{error}</span><button type="button" className="a-link" onClick={() => go("guides")}>목록으로</button></p>;
  if (!guide) return <p className="a-muted" role="status">불러오는 중입니다…</p>;

  const set = (key) => (e) => setGuide((g) => ({ ...g, [key]: e.target.value }));
  const live = saved?.status === "published";
  const locked = Boolean(saved?.ever_published);
  const descLen = guide.description.trim().length;

  const save = async (status) => {
    setBusy(status);
    setError("");
    try {
      const body = { ...guide, status, sort_order: Number(guide.sort_order) || 99 };
      delete body.ever_published; delete body.saved_at; delete body.published; delete body.updated;
      const res = await run(() => api.saveGuide(body, isNew && !saved ? null : saved.slug));
      sessionStorage.removeItem(DRAFT_KEY);
      const unpublished = status === "draft" && live && res.deploy === "requested";
      go("guides", null, unpublished ? { tone: "ok", text: "글을 내렸습니다. 1~2분 뒤 사이트에서 사라집니다." } : DEPLOY_NOTE[res.deploy]);
    } catch (err) {
      setError(err.message);
    } finally {
      setBusy("");
    }
  };

  const remove = async () => {
    if (!window.confirm(`‘${saved.title}’ 글을 지울까요? 지우면 되돌릴 수 없습니다.`)) return;
    setBusy("delete");
    try {
      const res = await run(() => api.deleteGuide(saved.slug));
      sessionStorage.removeItem(DRAFT_KEY);
      const gone = { requested: "글을 지웠습니다. 1~2분 뒤 사이트에서 사라집니다.", not_needed: "글을 지웠습니다." }[res.deploy];
      go("guides", null, gone ? { tone: "ok", text: gone } : { tone: "warn", text: DEPLOY_NOTE[res.deploy].text.replace("저장", "지우기") });
    } catch (err) {
      setError(err.message);
      setBusy("");
    }
  };

  const addImage = async () => {
    const file = fileRef.current?.files?.[0];
    if (!file) return setError("넣을 사진 파일을 골라 주세요.");
    if (!alt.trim()) return setError("사진 설명을 적어 주세요. 사진을 볼 수 없는 분에게 읽어 주는 글입니다.");
    if (file.size > 4 * 1024 * 1024) return setError("사진은 한 장에 4MB 까지 올릴 수 있습니다. 크기를 줄여서 다시 올려 주세요.");
    setBusy("image");
    setError("");
    try {
      const url = await run(() => api.uploadImage(file));
      const at = bodyRef.current?.selectionStart ?? guide.body_md.length;
      const text = `\n\n![${alt.trim().replace(/[[\]]/g, "")}](${url})\n\n`;
      setGuide((g) => ({ ...g, body_md: g.body_md.slice(0, at) + text + g.body_md.slice(at) }));
      setAlt("");
      fileRef.current.value = "";
    } catch (err) {
      setError(err.message);
    } finally {
      setBusy("");
    }
  };

  return (
    <section>
      <div className="a-head">
        <h1>{isNew ? "새 글 쓰기" : "글 고치기"} {saved && <span className={`a-tag ${saved.status}`}>{live ? "공개 중" : STATUS_LABEL[saved.status] || "임시"}</span>}</h1>
        {saved?.status === "review" && (
          <p className="a-note warn">
            자동으로 쓴 글입니다. 사실과 출처를 확인한 뒤 공개하세요.
            {guide.body_md.split(MARK).length > 1 && <> 본문에 <b>{MARK}</b> 표시가 {guide.body_md.split(MARK).length - 1}곳 있습니다. 공식 자료로 확인해 출처를 달거나 문장을 지워야 공개할 수 있습니다.</>}
          </p>
        )}
        <button type="button" className="a-btn" onClick={() => { sessionStorage.removeItem(DRAFT_KEY); go("guides"); }}>목록으로(저장 안 함)</button>
      </div>
      <form className="a-editor" onSubmit={(e) => e.preventDefault()}>
        <label>제목
          <input value={guide.title} onChange={set("title")} maxLength={200} placeholder="예: 지게차운전기능사, 50대도 딸 수 있을까" />
        </label>
        <label>주소 <span className="a-hint">영문 소문자·숫자·붙임표(-)만. 사이트 주소 /guide/<b>{guide.slug || "여기"}</b>/ 가 됩니다.{locked && " 한 번 공개한 글은 주소를 바꿀 수 없습니다."}</span>
          <input value={guide.slug} onChange={(e) => setGuide((g) => ({ ...g, slug: e.target.value.toLowerCase().replace(/[^a-z0-9-]/g, "-") }))} disabled={locked} placeholder="forklift-license-guide" />
        </label>
        <label>설명 <span className="a-hint">검색 결과에 보이는 글입니다. 80~160자가 알맞습니다. <b className={descLen && (descLen < 80 || descLen > 160) ? "off" : ""}>지금 {descLen}자</b></span>
          <textarea rows={3} value={guide.description} onChange={set("description")} maxLength={300} />
        </label>

        <div className="a-split">
          <label>본문 <span className="a-hint">## 작은 제목, **굵게**, - 목록, [글자](주소), 표를 쓸 수 있습니다.</span>
            <textarea ref={bodyRef} className="a-body" value={guide.body_md} onChange={set("body_md")} spellCheck={false} />
          </label>
          <div className="a-preview-col">
            <span className="a-label">미리보기</span>
            <div className="a-preview" dangerouslySetInnerHTML={{ __html: html || "<p class='a-muted'>본문을 쓰면 여기에 보입니다.</p>" }} />
          </div>
        </div>

        <fieldset className="a-image">
          <legend>사진 넣기</legend>
          <label>사진 파일 <span className="a-hint">jpg·png·webp·gif, 4MB 까지</span>
            <input ref={fileRef} type="file" accept="image/jpeg,image/png,image/webp,image/gif" />
          </label>
          <label>사진 설명 <span className="a-hint">사진을 볼 수 없는 분에게 읽어 주는 글</span>
            <input value={alt} onChange={(e) => setAlt(e.target.value)} maxLength={150} placeholder="예: 지게차 실기 시험장 모습" />
          </label>
          <button type="button" className="a-btn" onClick={addImage} disabled={busy === "image"}>{busy === "image" ? "올리는 중…" : "본문의 커서 자리에 넣기"}</button>
        </fieldset>

        <div className="a-row">
          <label>글 끝 단추 문구 <span className="a-hint">비우면 단추가 없습니다</span>
            <input value={guide.cta_label} onChange={set("cta_label")} maxLength={40} placeholder="내 지역 교육 과정 보기" />
          </label>
          <label>글 끝 단추 주소 <span className="a-hint">/ 또는 https:// 로 시작</span>
            <input value={guide.cta_url} onChange={set("cta_url")} maxLength={300} placeholder="/#search" />
          </label>
          <label>목록 순서 <span className="a-hint">작은 수가 위</span>
            <input type="number" min={0} max={999} value={guide.sort_order} onChange={set("sort_order")} />
          </label>
        </div>

        {error && <p className="a-error" role="alert">{error}</p>}
        <div className="a-actions a-sticky">
          {live ? (
            <>
              <button type="button" className="a-btn primary" onClick={() => save("published")} disabled={Boolean(busy)}>{busy === "published" ? "저장하는 중…" : "저장하고 사이트에 반영"}</button>
              <button type="button" className="a-btn" onClick={() => save("draft")} disabled={Boolean(busy)}>{busy === "draft" ? "내리는 중…" : "사이트에서 내리기"}</button>
            </>
          ) : (
            <>
              <button type="button" className="a-btn primary" onClick={() => save("published")} disabled={Boolean(busy)}>{busy === "published" ? "공개하는 중…" : "공개하기"}</button>
              {saved?.status === "review"
                ? <button type="button" className="a-btn" onClick={() => save("review")} disabled={Boolean(busy)}>{busy === "review" ? "저장하는 중…" : "검토 대기로 저장"}</button>
                : <button type="button" className="a-btn" onClick={() => save("draft")} disabled={Boolean(busy)}>{busy === "draft" ? "저장하는 중…" : "임시 저장"}</button>}
            </>
          )}
          {saved && <button type="button" className="a-btn danger" onClick={remove} disabled={Boolean(busy)}>글 지우기</button>}
        </div>
      </form>
    </section>
  );
}

// 막대 그래프(한 가지 값만 보여 주므로 범례 없이 제목이 이름을 대신한다). 숫자는 아래 '표로 보기'에서도 읽을 수 있다.
function Bars({ title, items, unit, every = 1 }) {
  const max = Math.max(1, ...items.map((i) => i.value));
  const [hover, setHover] = useState(null);
  const shown = hover ?? items.reduce((best, i) => (i.value > (best?.value ?? -1) ? i : best), null);
  return (
    <figure className="a-chart">
      <figcaption>
        <strong>{title}</strong>
        <span className="a-muted">{shown ? `${hover ? "" : "가장 많은 때: "}${shown.label} ${shown.value.toLocaleString()}${unit}` : ""}</span>
      </figcaption>
      <div className="a-bars" role="img" aria-label={`${title}. 아래 ‘표로 보기’에 숫자가 있습니다.`}>
        {items.map((i) => (
          <div key={i.label} className="a-bar-slot" onMouseEnter={() => setHover(i)} onMouseLeave={() => setHover(null)} onFocus={() => setHover(i)} onBlur={() => setHover(null)} tabIndex={0} title={`${i.label} ${i.value}${unit}`}>
            <div className="a-bar" style={{ height: `${(i.value / max) * 100}%` }} />
          </div>
        ))}
      </div>
      <div className="a-axis" aria-hidden="true">
        {items.map((i, n) => <span key={i.label}>{n % every === 0 ? i.short : ""}</span>)}
      </div>
      <details>
        <summary>표로 보기</summary>
        <div className="a-table-wrap"><table className="a-table small"><tbody>{items.map((i) => <tr key={i.label}><th scope="row">{i.label}</th><td>{i.value.toLocaleString()}{unit}</td></tr>)}</tbody></table></div>
      </details>
    </figure>
  );
}

function Stats({ run }) {
  const [days, setDays] = useState(30);
  const data = useLoad(run, () => api.stats(days), [days]);
  const status = useLoad(run, api.status);
  const queue = useLoad(run, api.keywordQueue);
  const s = data.data;
  return (
    <section>
      <div className="a-head">
        <h1>방문 통계</h1>
        <div className="a-seg" role="group" aria-label="기간">
          {[7, 30, 90].map((d) => <button key={d} type="button" className={days === d ? "on" : ""} aria-pressed={days === d} onClick={() => setDays(d)}>최근 {d}일</button>)}
        </div>
      </div>
      <Loading state={data} />
      {s && (
        <>
          <div className="a-tiles">
            <div className="a-tile"><span>오늘 방문자</span><strong>{s.today.visitors.toLocaleString()}<small>명</small></strong><em>본 페이지 {s.today.views.toLocaleString()}번</em></div>
            <div className="a-tile"><span>어제 방문자</span><strong>{s.yesterday.visitors.toLocaleString()}<small>명</small></strong><em>본 페이지 {s.yesterday.views.toLocaleString()}번</em></div>
            <div className="a-tile"><span>최근 {days}일 방문</span><strong>{s.days.reduce((n, d) => n + d.visitors, 0).toLocaleString()}<small>명</small></strong><em>날마다 센 방문자를 더한 수</em></div>
          </div>
          <p className="a-hint block">방문자는 쿠키 없이 하루 단위로 가립니다. 같은 사람이 다음 날 다시 오면 새 방문자로 셉니다. 검색 로봇은 세지 않습니다.</p>

          <Bars title="날짜별 방문자" unit="명" every={days === 7 ? 1 : days === 30 ? 5 : 15}
            items={s.days.map((d) => ({ label: fmtDay(d.day), short: fmtDay(d.day).replace("월 ", "/").replace("일", ""), value: d.visitors }))} />
          <Bars title="시간대별로 본 페이지 수" unit="번" every={3}
            items={s.hours.map((n, h) => ({ label: `${h}시`, short: `${h}시`, value: n }))} />

          <div className="a-two">
            <div>
              <h2>어디서 왔나</h2>
              {s.sources.length ? <SimpleTable head={["들어온 곳", "방문"]} rows={s.sources.map((r) => [r.ref_host, `${r.visitors}명`])} /> : <p className="a-empty">아직 기록이 없습니다.</p>}
            </div>
            <div>
              <h2>검색어</h2>
              <p className="a-hint block">구글은 검색어를 알려 주지 않고, 네이버·다음도 알려 주지 않을 때가 많아 일부만 보입니다. 전체 검색어는 <a href="https://search.google.com/search-console" target="_blank" rel="noreferrer">구글 서치 콘솔</a>과 <a href="https://searchadvisor.naver.com/" target="_blank" rel="noreferrer">네이버 서치어드바이저</a>에서 볼 수 있습니다.</p>
              {s.keywords.length ? <SimpleTable head={["검색어", "횟수"]} rows={s.keywords.map((r) => [r.keyword, `${r.visits}번`])} /> : <p className="a-empty">넘어온 검색어가 아직 없습니다.</p>}
            </div>
          </div>

          <h2>많이 본 페이지</h2>
          {s.pages.length ? <SimpleTable head={["페이지", "본 횟수", "평균 머문 시간"]} rows={s.pages.map((p) => [pageName(p.path), `${p.views}번`, fmtStay(p.avg_seconds)])} /> : <p className="a-empty">아직 기록이 없습니다.</p>}

          <h2>최근 방문 {s.recent.length}건</h2>
          {s.recent.length ? (
            <div className="a-table-wrap">
              <table className="a-table">
                <thead><tr><th>언제</th><th>어디서</th><th>본 페이지(머문 시간)</th><th>합계</th></tr></thead>
                <tbody>
                  {s.recent.map((v, n) => (
                    <tr key={n}>
                      <td className="a-nowrap">{fmtDate(v.at)}</td>
                      <td>{v.ref_host}{v.keyword && <span className="a-sub">검색어: {v.keyword}</span>}</td>
                      <td>{v.pages.map((p, i) => <span key={i} className="a-step">{pageName(p.path)} <em>{fmtStay(p.seconds)}</em></span>)}</td>
                      <td className="a-nowrap">{fmtStay(v.total_seconds)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          ) : <p className="a-empty">아직 방문 기록이 없습니다. 사이트가 열리면 여기에 쌓입니다.</p>}
        </>
      )}

      <h2>사이트 현황</h2>
      <Loading state={status} />
      {status.data && (
        <ul className="a-status">
          <li><b>글</b> 공개 {status.data.guides.published}편 · 검토 대기 {status.data.guides.review ?? 0}편 · 임시 {status.data.guides.draft}편</li>
          {status.data.autowrite && <li><b>자동 글 작성</b> <Mark ok={status.data.autowrite.CRON_SECRET && status.data.autowrite.ANTHROPIC_API_KEY && status.data.autowrite.GOOGLE_ADS_REFRESH_TOKEN} no="꺼짐: CRON_SECRET·ANTHROPIC_API_KEY·GOOGLE_ADS_REFRESH_TOKEN 환경 변수를 확인하세요" /></li>}
          {status.data.last_autowrite_error && <li><b>마지막 자동 작성 오류</b> {status.data.last_autowrite_error}</li>}
          <li><b>마지막 반영 요청</b> {fmtDate(status.data.last_deploy_request)}</li>
          <li><b>자동 반영(배포 훅)</b> <Mark ok={status.data.deploy_hook} no="없음: Vercel 에서 Deploy Hook 을 만들어 DEPLOY_HOOK_URL 로 넣어 주세요" /></li>
          <li><b>사진 저장소</b> <Mark ok={status.data.images} no="없음: Vercel 에서 Blob 저장소를 연결해 주세요" /></li>
          <li><b>고용24 채용 키</b> <Mark ok={status.data.keys.WORK24_JOB_KEY} /></li>
          <li><b>고용24 훈련 키</b> <Mark ok={status.data.keys.WORK24_TRAINING_KEY} /></li>
          <li><b>공공데이터포털 키</b> <Mark ok={status.data.keys.DATA_GO_KR_KEY} no="없음(없어도 동작)" /></li>
        </ul>
      )}

      <h2>키워드 대기열</h2>
      <p className="a-hint block">매주 월요일 오전 9시에 아래 시드로 구글 키워드 플래너를 조회해 채웁니다('대기'가 20개 이상이면 건너뜀). 매일 오전 7시에 점수가 가장 높은 '대기' 키워드로 글 1편을 써서 '검토 대기'로 저장합니다.</p>
      <Loading state={queue} />
      {queue.data && (
        <>
          <ul className="a-status">
            <li><b>상태</b> {Object.entries(queue.data.counts).map(([k, n]) => `${k} ${n}`).join(" · ")}</li>
            <li><b>시드</b> {queue.data.seeds.length ? queue.data.seeds.map((x) => x.active ? x.seed : `${x.seed}(꺼짐)`).join(", ") : "아직 없음(첫 수집 때 기본 시드가 들어갑니다)"}</li>
          </ul>
          {queue.data.waiting.length ? <SimpleTable head={["점수 순 대기 키워드", "월 검색", "상단 입찰가 상한", "점수"]}
            rows={queue.data.waiting.map((k) => [k.keyword, k.avg_monthly_searches.toLocaleString(), `${k.bid_high.toLocaleString()}원`, Math.round(k.score).toLocaleString()])} />
            : <p className="a-empty">대기 중인 키워드가 없습니다.</p>}
        </>
      )}
    </section>
  );
}

const Mark = ({ ok, no = "없음" }) => <span className={ok ? "a-yes" : "a-no"}>{ok ? "연결됨" : no}</span>;

function SimpleTable({ head, rows }) {
  return (
    <div className="a-table-wrap">
      <table className="a-table">
        <thead><tr>{head.map((h) => <th key={h}>{h}</th>)}</tr></thead>
        <tbody>{rows.map((r, n) => <tr key={n}>{r.map((c, i) => <td key={i}>{c}</td>)}</tr>)}</tbody>
      </table>
    </div>
  );
}

function Admins({ run, who, setNotice }) {
  return who.role === "owner" ? <OwnerAdmins run={run} who={who} setNotice={setNotice} /> : <MyPassword run={run} setNotice={setNotice} />;
}

function OwnerAdmins({ run, who, setNotice }) {
  const list = useLoad(run, api.listAdmins);
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState("");
  const add = async (e) => {
    e.preventDefault();
    setError("");
    try {
      await run(() => api.addAdmin(email, password));
      setNotice({ tone: "ok", text: `${email} 님을 관리자로 더했습니다. 정한 비밀번호를 직접 전해 주세요.` });
      setEmail(""); setPassword("");
      list.reload();
    } catch (err) {
      setError(err.message);
    }
  };
  const remove = async (target) => {
    if (!window.confirm(`${target} 님을 관리자에서 뺄까요? 바로 들어올 수 없게 됩니다.`)) return;
    try {
      await run(() => api.removeAdmin(target));
      setNotice({ tone: "ok", text: `${target} 님을 뺐습니다.` });
      list.reload();
    } catch (err) {
      setNotice({ tone: "bad", text: err.message });
    }
  };
  return (
    <section>
      <div className="a-head"><h1>관리자</h1></div>
      <ul className="a-status">
        <li><b>대표</b> {who.email} <span className="a-hint">비밀번호는 Vercel 환경 변수(ADMIN_PASSWORD)에서 바꿉니다</span></li>
      </ul>
      <Loading state={list} />
      {list.data && (list.data.length ? (
        <SimpleTable head={["이메일", "더한 때", ""]} rows={list.data.map((a) => [a.email, fmtDate(a.created_at), <button key="x" type="button" className="a-btn danger small" onClick={() => remove(a.email)}>빼기</button>])} />
      ) : <p className="a-empty">다른 관리자가 없습니다.</p>)}
      <form className="a-card a-form" onSubmit={add}>
        <h2>관리자 더하기</h2>
        <p className="a-hint block">더한 관리자는 글·사진·통계를 모두 쓸 수 있고, 관리자를 더하거나 빼지는 못합니다.</p>
        <label>이메일
          <input type="email" required value={email} onChange={(e) => setEmail(e.target.value)} autoComplete="off" />
        </label>
        <label>처음 비밀번호 <span className="a-hint">10자 이상. 본인이 들어와서 바꿀 수 있습니다.</span>
          <input type="text" required minLength={10} value={password} onChange={(e) => setPassword(e.target.value)} autoComplete="off" />
        </label>
        {error && <p className="a-error" role="alert">{error}</p>}
        <button type="submit" className="a-btn primary">관리자 더하기</button>
      </form>
    </section>
  );
}

function MyPassword({ run, setNotice }) {
  const [current, setCurrent] = useState("");
  const [next, setNext] = useState("");
  const [error, setError] = useState("");
  const submit = async (e) => {
    e.preventDefault();
    setError("");
    try {
      await run(() => api.changePassword(current, next));
      setNotice({ tone: "ok", text: "비밀번호를 바꿨습니다." });
      setCurrent(""); setNext("");
    } catch (err) {
      setError(err.message);
    }
  };
  return (
    <section>
      <div className="a-head"><h1>내 비밀번호</h1></div>
      <form className="a-card a-form" onSubmit={submit}>
        <label>지금 비밀번호
          <input type="password" required autoComplete="current-password" value={current} onChange={(e) => setCurrent(e.target.value)} />
        </label>
        <label>새 비밀번호 <span className="a-hint">10자 이상</span>
          <input type="password" required minLength={10} autoComplete="new-password" value={next} onChange={(e) => setNext(e.target.value)} />
        </label>
        {error && <p className="a-error" role="alert">{error}</p>}
        <button type="submit" className="a-btn primary">비밀번호 바꾸기</button>
      </form>
    </section>
  );
}
