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

-- 키워드 대기열: Google Ads 키워드 플래너 숫자(app/keywords.py 가 채움)와 자동 글 작성 상태(app/autowrite.py)
-- status: 대기 → 작성중 → 발행됨(관리자 화면에 '검토 대기' 글로 저장됨) / 제외(검색 50 미만이거나 두 번 실패)
-- post_id: 그 키워드로 쓴 글의 주소(guides.slug). 글 주소를 바꾸면 따라 바뀌고, 글을 지우면 비워진다.
CREATE TABLE IF NOT EXISTS keyword_queue (
  site text NOT NULL DEFAULT 'jobmatch',
  keyword text NOT NULL,
  avg_monthly_searches integer NOT NULL DEFAULT 0,
  competition text NOT NULL DEFAULT '',
  bid_low integer NOT NULL DEFAULT 0,
  bid_high integer NOT NULL DEFAULT 0,
  score numeric NOT NULL DEFAULT 0,
  status text NOT NULL DEFAULT '대기',
  seed text NOT NULL DEFAULT '',
  fetched_at timestamptz NOT NULL DEFAULT now(),
  post_id text REFERENCES guides (slug) ON UPDATE CASCADE ON DELETE SET NULL,
  claimed_at timestamptz,
  attempts integer NOT NULL DEFAULT 0,
  PRIMARY KEY (site, keyword)
);

CREATE INDEX IF NOT EXISTS keyword_queue_pick ON keyword_queue (site, status, score DESC);

-- 키워드 수집에 넣는 시드. active 를 false 로 바꾸면 다음 수집부터 빠진다.
CREATE TABLE IF NOT EXISTS keyword_seeds (
  site text NOT NULL DEFAULT 'jobmatch',
  seed text NOT NULL,
  active boolean NOT NULL DEFAULT true,
  created_at timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (site, seed)
);
