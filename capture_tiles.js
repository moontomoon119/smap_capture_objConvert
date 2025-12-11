// Playwright 기반 S-Map 타일(wgl/jpg) 자동 수집 스크립트
// 사용법:
//   1) npm install playwright
//   2) node capture_tiles.js
//   3) 열린 브라우저에서 S-Map 페이지를 탐색/줌하여 타일을 로드하면
//      응답이 200인 wgl/jpg를 smap_tiles/ 폴더에 덮어쓴다.

const { chromium } = require("playwright");
const fs = require("fs");
const path = require("path");

// 필요시 사용 중인 크롬 프로필을 지정하면 로그인/쿠키를 재사용할 수 있다.
// 예) const USER_DATA_DIR = "C:\\\\Users\\\\admin\\\\AppData\\\\Local\\\\Google\\\\Chrome\\\\User Data";
const USER_DATA_DIR = null;

const START_URL = "https://smap.seoul.go.kr/";
const OUT_DIR = path.join(__dirname, "smap_tiles");

// /tile.sqlite/{base}/{z}/{x}/{y}.{ext} 패턴만 저장
const TILE_REGEX = /tile\.sqlite\/([^/]+)\/(\d+)\/(\d+)\/(\d+)\.(wgl|jpg)$/i;
const MIN_WGL_BYTES = 64; // 너무 작은 wgl(빈 응답) 무시
const MIN_JPG_BYTES = 1024; // 썸네일/오류 응답 회피용

async function main() {
  await fs.promises.mkdir(OUT_DIR, { recursive: true });

  const browser = USER_DATA_DIR
    ? await chromium.launchPersistentContext(USER_DATA_DIR, {
        headless: false,
        args: ["--disable-features=IsolateOrigins,site-per-process"],
      })
    : await chromium.launch({ headless: false });

  const page = USER_DATA_DIR
    ? browser.pages()[0] || (await browser.newPage())
    : await browser.newPage();

  const seen = new Set();

  page.on("response", async (resp) => {
    const url = resp.url();
    const m = url.match(TILE_REGEX);
    if (!m) return;
    if (resp.status() !== 200) return;

    const [, base, z, x, y, ext] = m;
    const filename = `${base}_${z}_${x}_${y}.${ext}`.toLowerCase();
    if (seen.has(filename)) return;

    try {
      const buf = await resp.body();
      if (!buf || !buf.length) return;

      // 최소 크기 필터로 빈 응답/오류를 건너뛴다.
      if (ext === "wgl" && buf.length < MIN_WGL_BYTES) return;
      if (ext === "jpg" && buf.length < MIN_JPG_BYTES) return;

      const outPath = path.join(OUT_DIR, filename);
      await fs.promises.writeFile(outPath, buf);
      seen.add(filename);
      console.log(`saved ${filename} (${buf.length} bytes)`);
    } catch (err) {
      console.error(`save failed for ${url}:`, err.message);
    }
  });

  console.log("브라우저가 열립니다. 지도를 이동/줌하여 타일을 로드하세요. 종료: Ctrl+C");
  await page.goto(START_URL);
}

main().catch((err) => {
  console.error(err);
  process.exit(1);
});

