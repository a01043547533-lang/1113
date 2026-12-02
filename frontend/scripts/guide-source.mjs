// 빌드할 때 안내 글을 어디서 읽을지 정한다.
//   DB(DATABASE_URL)가 있으면 → 관리자 페이지에서 '공개'한 글
//   없으면(내 PC 등)        → 글 파일(content/guides/*.md)
//
// DB 를 처음 연결한 빌드에서는 글 파일을 DB 에 한 번 넣는다(settings 표의 seeded 표시로 한 번만).
// 그 뒤로는 관리자 페이지가 글의 주인이라, 글을 모두 내리거나 지워도 글 파일로 되살아나지 않는다.
// DB 에 닿지 못하면 오류를 내어 빌드를 실패시킨다 → Vercel 은 이전 배포를 그대로 둔다(글이 사라진 채 배포되지 않음).
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";
import { loadGuidesFromFiles } from "./build-guides.mjs";

// 표 만드는 문장은 파이썬(backend/app/store.py)과 같은 파일을 읽는다
const SCHEMA_FILE = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..", "..", "backend", "app", "schema.sql");

export function schemaStatements(file = SCHEMA_FILE) {
  const lines = fs.readFileSync(file, "utf8").split(/\r?\n/).filter((line) => !line.trim().startsWith("--"));
  return lines.join("\n").split(";").map((s) => s.trim()).filter(Boolean);
}

// db: { query(sql, params) → { rows } } 꼴이면 된다(pg.Client, PGlite 모두 맞음). 없으면 null.
export async function loadGuides({ db, filesDir }) {
  if (!db) return loadGuidesFromFiles(filesDir);

  for (const sql of schemaStatements()) await db.query(sql);

  const seeded = await db.query("SELECT 1 FROM settings WHERE key = 'seeded'");
  if (!seeded.rows.length) {
    for (const g of loadGuidesFromFiles(filesDir)) {
      await db.query(
        `INSERT INTO guides (slug, title, description, body_md, status, published, updated, sort_order, cta_label, cta_url, ever_published)
         VALUES ($1, $2, $3, $4, 'published', $5, $6, $7, $8, $9, true)
         ON CONFLICT (slug) DO NOTHING`,
        [g.meta.slug, g.meta.title, g.meta.description, g.body.trim(), g.meta.published, g.meta.updated, g.meta.order,
          g.meta.cta_label || "", g.meta.cta_url || ""]);
    }
    await db.query("INSERT INTO settings (key, value) VALUES ('seeded', $1) ON CONFLICT (key) DO NOTHING", [new Date().toISOString()]);
  }

  // 날짜는 DB 에서 글자열로 바꿔 받는다(자바스크립트 Date 로 받으면 시간대 때문에 하루가 밀릴 수 있다)
  const { rows } = await db.query(
    `SELECT slug, title, description, body_md, sort_order, cta_label, cta_url,
            to_char(published, 'YYYY-MM-DD') AS published, to_char(updated, 'YYYY-MM-DD') AS updated
       FROM guides
      WHERE status = 'published' AND published IS NOT NULL
      ORDER BY sort_order ASC, published DESC, slug ASC`);
  return rows.map((r) => ({
    meta: {
      slug: r.slug, title: r.title, description: r.description, published: r.published, updated: r.updated || r.published,
      order: Number(r.sort_order), cta_label: r.cta_label, cta_url: r.cta_url,
    },
    body: r.body_md,
  }));
}

// 빌드 스크립트가 쓰는 입구: 환경 변수에 DB 주소가 있으면 연결해서 읽고, 끝나면 연결을 닫는다.
export async function loadGuidesForBuild({ databaseUrl, filesDir }) {
  if (!databaseUrl) return { guides: await loadGuides({ db: null, filesDir }), from: "글 파일" };
  const { default: pg } = await import("pg");
  const local = /@(localhost|127\.0\.0\.1)[:/]/.test(databaseUrl);
  const client = new pg.Client({ connectionString: databaseUrl, ssl: local ? false : { rejectUnauthorized: true }, connectionTimeoutMillis: 15000 });
  await client.connect();
  try {
    return { guides: await loadGuides({ db: client, filesDir }), from: "DB" };
  } finally {
    await client.end();
  }
}
