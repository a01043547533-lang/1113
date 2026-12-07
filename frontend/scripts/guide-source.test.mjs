// 빌드할 때 안내 글을 어디서 읽는지 시험한다. DB 는 PGlite(프로그램 안에서 도는 진짜 Postgres)로 대신한다.
import test from "node:test";
import assert from "node:assert/strict";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { PGlite } from "@electric-sql/pglite";
import { loadGuides, schemaStatements } from "./guide-source.mjs";

function filesDir(files = { "from-file": { order: 1, published: "2026-12-01" } }) {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), "jm-guides-"));
  for (const [slug, meta] of Object.entries(files)) {
    fs.writeFileSync(path.join(dir, `${slug}.md`),
      `---\ntitle: ${slug} 제목\ndescription: ${slug} 설명\npublished: ${meta.published}\norder: ${meta.order}\ncta_label: 단추\ncta_url: /#search\n---\n\n${slug} 본문`);
  }
  return dir;
}

async function insert(db, slug, over = {}) {
  const g = { title: `${slug} 제목`, description: "설명", body_md: "본문", status: "published", published: "2026-12-01", updated: "2026-12-02", sort_order: 99, ...over };
  await db.query(
    "INSERT INTO guides (slug, title, description, body_md, status, published, updated, sort_order) VALUES ($1,$2,$3,$4,$5,$6,$7,$8)",
    [slug, g.title, g.description, g.body_md, g.status, g.published, g.updated, g.sort_order]);
}

async function seededDb() {
  const db = new PGlite();
  for (const sql of schemaStatements()) await db.query(sql);
  await db.query("INSERT INTO settings (key, value) VALUES ('seeded', 'x'), ('seeded:from-file', 'x')");
  return db;
}

test("DB 가 없으면 글 파일에서 읽는다", async () => {
  const guides = await loadGuides({ db: null, filesDir: filesDir() });
  assert.deepEqual(guides.map((g) => g.meta.slug), ["from-file"]);
});

test("표 만드는 문장이 진짜 Postgres 에서 돌고, 두 번 돌려도 된다", async () => {
  const db = new PGlite();
  for (let i = 0; i < 2; i++) for (const sql of schemaStatements()) await db.query(sql);
  const { rows } = await db.query("SELECT table_name FROM information_schema.tables WHERE table_schema = 'public' ORDER BY 1");
  assert.deepEqual(rows.map((r) => r.table_name), ["admins", "guides", "keyword_queue", "keyword_seeds", "login_attempts", "settings", "visits"]);
});

test("처음 연결한 DB 에는 글 파일을 공개 글로 넣고 표시를 남긴다", async () => {
  const db = new PGlite();
  const guides = await loadGuides({ db, filesDir: filesDir() });
  assert.equal(guides.length, 1);
  assert.deepEqual(guides[0].meta, {
    slug: "from-file", title: "from-file 제목", description: "from-file 설명", published: "2026-12-01", updated: "2026-12-01",
    order: 1, cta_label: "단추", cta_url: "/#search",
  });
  assert.equal(guides[0].body.trim(), "from-file 본문");
  const { rows } = await db.query("SELECT status, ever_published FROM guides WHERE slug = 'from-file'");
  assert.deepEqual(rows, [{ status: "published", ever_published: true }]);
  assert.equal((await db.query("SELECT 1 FROM settings WHERE key = 'seeded'")).rows.length, 1);
});

test("처음 넣을 때 같은 주소의 글이 이미 있으면 덮어쓰지 않는다", async () => {
  const db = new PGlite();
  for (const sql of schemaStatements()) await db.query(sql);
  await insert(db, "from-file", { title: "관리자가 먼저 쓴 글" });
  const guides = await loadGuides({ db, filesDir: filesDir() });
  assert.equal(guides[0].meta.title, "관리자가 먼저 쓴 글");
});

test("한 번 넣은 뒤에는 글을 모두 내려도 글 파일로 되살아나지 않는다", async () => {
  const db = new PGlite();
  await loadGuides({ db, filesDir: filesDir() });
  await db.query("UPDATE guides SET status = 'draft'");
  assert.deepEqual(await loadGuides({ db, filesDir: filesDir() }), []);
  await db.query("DELETE FROM guides");
  assert.deepEqual(await loadGuides({ db, filesDir: filesDir() }), []);
});

test("나중에 더한 글 파일은 다음 빌드에서 한 번 들어간다(먼저 있던 글은 그대로)", async () => {
  const db = new PGlite();
  await loadGuides({ db, filesDir: filesDir() });
  await db.query("UPDATE guides SET title = '관리자가 고친 제목' WHERE slug = 'from-file'");
  const more = { "from-file": { order: 1, published: "2026-12-01" }, "added-later": { order: 2, published: "2026-12-02" } };
  const guides = await loadGuides({ db, filesDir: filesDir(more) });
  assert.deepEqual(guides.map((g) => [g.meta.slug, g.meta.title]), [["from-file", "관리자가 고친 제목"], ["added-later", "added-later 제목"]]);
});

test("나중에 더한 글 파일도 한 번 들어간 뒤에는 내리거나 지워도 되살아나지 않는다", async () => {
  const db = new PGlite();
  const more = { "from-file": { order: 1, published: "2026-12-01" }, "added-later": { order: 2, published: "2026-12-02" } };
  await loadGuides({ db, filesDir: filesDir() });
  await loadGuides({ db, filesDir: filesDir(more) });
  await db.query("DELETE FROM guides WHERE slug = 'added-later'");
  assert.deepEqual((await loadGuides({ db, filesDir: filesDir(more) })).map((g) => g.meta.slug), ["from-file"]);
});

test("예전 방식(seeded 표시 하나)으로 넣은 DB 에서도 새 글 파일만 들어가고 있던 글은 덮어쓰지 않는다", async () => {
  const db = new PGlite();
  for (const sql of schemaStatements()) await db.query(sql);
  await db.query("INSERT INTO settings (key, value) VALUES ('seeded', '2026-12-02T08:00:00.000Z')");
  await insert(db, "from-file", { title: "관리자가 고친 제목", sort_order: 1 });
  const more = { "from-file": { order: 1, published: "2026-12-01" }, "added-later": { order: 2, published: "2026-12-02" } };
  const guides = await loadGuides({ db, filesDir: filesDir(more) });
  assert.deepEqual(guides.map((g) => [g.meta.slug, g.meta.title]), [["from-file", "관리자가 고친 제목"], ["added-later", "added-later 제목"]]);
});

test("임시 글은 빼고, 목록 순서(작은 수 먼저)와 최신 순으로 돌려준다", async () => {
  const db = await seededDb();
  await insert(db, "second-old", { sort_order: 2, published: "2026-11-01" });
  await insert(db, "second-new", { sort_order: 2, published: "2026-12-01" });
  await insert(db, "first-one", { sort_order: 1 });
  await insert(db, "hidden-draft", { status: "draft", sort_order: 0 });
  const guides = await loadGuides({ db, filesDir: filesDir() });
  assert.deepEqual(guides.map((g) => g.meta.slug), ["first-one", "second-new", "second-old"]);
});

test("날짜는 시간대와 상관없이 적힌 그대로 YYYY-MM-DD 로 나온다", async () => {
  const db = await seededDb();
  await insert(db, "dated-one", { published: "2026-01-01", updated: "2026-12-31" });
  const [g] = await loadGuides({ db, filesDir: filesDir() });
  assert.equal(g.meta.published, "2026-01-01");
  assert.equal(g.meta.updated, "2026-12-31");
});

test("DB 에 닿지 못하면 글 없이 넘어가지 않고 오류를 낸다(빌드 실패 → 이전 배포가 남음)", async () => {
  const broken = { query: async () => { throw new Error("connection refused"); } };
  await assert.rejects(loadGuides({ db: broken, filesDir: filesDir() }), /connection refused/);
});

test("글 파일의 판 번호(revision)를 올리면 본문만 한 번 다시 넣고, 그 뒤 관리자 수정은 덮지 않는다", async () => {
  const db = await seededDb();
  await insert(db, "from-file", { title: "관리자가 고친 제목", body_md: "옛 본문" });
  const dir = filesDir();
  const file = path.join(dir, "from-file.md");
  // 판 번호가 없으면 그대로
  assert.equal((await loadGuides({ db, filesDir: dir }))[0].body, "옛 본문");
  fs.writeFileSync(file, fs.readFileSync(file, "utf8").replace("order: 1", "order: 1\nrevision: 2"));
  const [g] = await loadGuides({ db, filesDir: dir });
  assert.equal(g.body, "from-file 본문");
  assert.equal(g.meta.title, "관리자가 고친 제목");
  // 같은 판은 다시 넣지 않는다
  await db.query("UPDATE guides SET body_md = '관리자가 다시 고침' WHERE slug = 'from-file'");
  assert.equal((await loadGuides({ db, filesDir: dir }))[0].body, "관리자가 다시 고침");
});
