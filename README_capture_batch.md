## S-Map 타일 수집 · 일괄 변환 사용법

### 필요 파일
- `capture_tiles.js` : 브라우저로 `wgl/jpg` 타일 자동 수집 (빈 응답 필터 있음)
- `batch_convert_smap.py` : 수집된 `wgl+jpg` 쌍을 한 번에 `obj+mtl`로 변환

### 1) 모듈 설치
```bash
# Node.js 모듈 설치
npm install
```

### 2) 타일 수집
```bash
node capture_tiles.js
```
- 브라우저가 열리면 smap.seoul.go.kr에서 이동/줌
- 응답 200인 wgl/jpg 타일만 smap_tiles/ 폴더에 저장
- 빈 응답/작은 파일은 자동 건너뜀
- 필요시 크롬 프로필 재사용: `capture_tiles.js`의 `USER_DATA_DIR`에 로컬 프로필 경로를 넣고 실행

### 3) 일괄 변환
```bash
# 기본 변환 (V 플립 끔)
python batch_convert_smap.py
```

### 결과
- 각 `*.wgl` 파일 옆에 `*.obj`/`*.mtl` 파일 생성
- `map_Kd`는 짝 JPG 파일(또는 임베디드 TGA)을 참조
- Rhino 등에서 PNG를 요구하면 JPG를 PNG로 변환해 같은 폴더에 두고 `map_Kd` 경로를 맞추면 됨

