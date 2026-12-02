-- 관리자 페이지가 쓰는 표. 없으면 만든다(여러 번 돌려도 안전).
-- 파이썬(app/store.py)과 빌드 스크립트(frontend/scripts/guide-source.mjs)가 이 파일 하나를 같이 읽는다.
-- 문장은 세미콜론으로 나눠 하나씩 실행하므로, 문장 안에 세미콜론을 쓰지 않는다.

CREATE TABLE IF NOT EXISTS guides (
  slug text PRIMARY KEY,
  title text NOT NULL DEFAULT '',
  description text NOT NULL DEFAULT '',
  body_md text NOT NULL DEFAULT '',
  status text NOT NULL DEFAULT 'draft',
  published date,
  updated date,
  sort_order integer NOT NULL DEFAULT 99,
  cta_label text NOT NULL DEFAULT '',
  cta_url text NOT NULL DEFAULT '',
  ever_published boolean NOT NULL DEFAULT false,
  created_at timestamptz NOT NULL DEFAULT now(),
  saved_at timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS settings (
  key text PRIMARY KEY,
  value text NOT NULL
);

CREATE TABLE IF NOT EXISTS login_attempts (
  ip text NOT NULL,
  at timestamptz NOT NULL
);

CREATE TABLE IF NOT EXISTS admins (
  email text PRIMARY KEY,
  password_hash text NOT NULL,
  created_at timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS visits (
  id text PRIMARY KEY,
  day date NOT NULL,
  at timestamptz NOT NULL,
  visitor text NOT NULL,
  path text NOT NULL,
  ref_host text NOT NULL DEFAULT '',
  keyword text NOT NULL DEFAULT '',
  seconds integer NOT NULL DEFAULT 0
);

CREATE INDEX IF NOT EXISTS visits_day ON visits (day);
