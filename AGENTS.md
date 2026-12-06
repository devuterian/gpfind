# gpfind 작업 메모

공개 레포다. 개인 경로, 계정, 메일, 쿠키, 앨범 키는 커밋하지 않는다. 개인 메모, 백업, 캡처 스크립트, 참고 소스는 `local/`(git 제외)에 둔다. 처음이면 `local/NOTES.md`부터 읽는다.

## 구조

- `gpfind`: 한 파일짜리 CLI. `~/.local/share/google-photos-sync/.venv`의 파이썬으로 자기 자신을 다시 실행한다.
- `install.sh`: google-photos-sync를 고정 커밋으로 받고 `~/.local/bin/gpfind` 링크를 건다.
- 로그인 정보: `~/.local/share/google-photos-sync/gpsync-data`(cookies.txt, browser-profile). 이 레포에 절대 넣지 않는다.

## 쓰는 Google 포토 웹 요청 (batchexecute)

전부 웹 앱이 실제로 보낸 요청을 잡아서 확인한 형식이다. 바꾸는 요청은 `call(..., write=True)`로 보내서 재시도하지 않는다.

| 기능 | rpcid | 요청 | 비고 |
|---|---|---|---|
| 앨범 목록 | `Z5xsfc` | `[page, null, null, null, 1, null, null, 100, [2], 5]` | 공유 앨범은 공유용 키로 나옴. 원래 키는 확장 `"72930366"` 8번 |
| 앨범 안 항목 | `snAcKc` | `[albumKey, page, null, authKey]` | `[3][5][1]` = 앨범 주인 계정 번호. 내 번호는 전역값 `qDCSke` |
| 해시 대조 | `swbisb` | `[[sha1_base64...], null, 3, 0]` | 없으면 payload null. 결과 `[[[hash, [mediaKey, ...]], ...]]` |
| 링크 만들기 | `SFKp8c` | share() 참고 | 옵션 `[[1,1],[1,2]]` 공동작업, `[2,*]` 댓글, `[3,1]` 링크 공유(0이면 링크 공유 꺼진 채로 생김) |
| 공동작업 끄기 | `SUI3Qb` | `[[sharedKey], null, null, [[[1,1],0],[[1,2],0]]]` | 지금은 안 씀(만들 때 옵션으로 끔) |
| 촬영 장소 숨김 | `X8k0cf` | `[[sharedKey], [2], [2, null, <전역값 thykhd>, 697]]` | 697은 웹이 보낸 값 그대로, 뜻 모름 |
| 링크 공유 끄기 | `NGGKab` | `[sharedKey, 1, 2]` | 끄면 앨범 키가 원래 키로 돌아감 |
| 앨범 삭제 | `nV6Qv` | `[null, null, [[원래키, null, 1]]]` | 공유용 키로 보내면 오류 `[3]` |
| 휴지통 목록 | `zy0IHe` | `[page]` | 항목 `[0]` = 미디어 키 |
| 잠금 폴더 목록 | `nMFwOc` | `[page]` | 결과 `[다음 페이지, [항목...]]`, 항목 `[0]` 미디어 키, `[3]` 중복 키. 100개씩. 재인증 끝나면 `[7]` |
| 잠금 폴더 항목 주소 | `VrseUb` | `[key, null, null, 1, null, null, 1, [1]]` | 웹이 보낸 형식. gpsync의 5칸 형식은 잠금 항목에 `[5]`. 약 30%는 주소 없음 → `pLFTfd` `[[key], null, null]`로 받음 |
| 잠금 폴더에 넣기 | `StLnCe` | `[[중복키...], []]` | GPTK 형식, 테스트 PNG로만 확인. 지금은 안 씀 |
| 잠금 해제 | `Pp2Xxe` | `[[중복키...]]` | GPTK 형식, 테스트 PNG로 넣기·빼기 확인. 응답 `[null, [[[1, [미디어 키]]]]]` |

응답 봉투 `["wrb.fr", rpcid, payload, ..., [오류코드]]`에서 payload가 null이고 5번에 코드가 있으면 거절이다(`[3]` 잘못된 요청, `[5]` 없음).

## 새 요청을 잡는 법

`local/scripts/unshare/explore.py`처럼 headless Chromium을 gpsync browser-profile로 띄워 웹에서 버튼을 누르고 batchexecute 요청과 응답을 기록한다. 브라우저를 띄우면 Google 쿠키가 바뀌어서 cookies.txt가 낡는다. 끝날 때 꼭 `write_netscape_cookies`로 다시 저장한다(실패해도 `finally`에서).

## 잠금 폴더

- 사용자 요청: 잠금 폴더 사진 화면(스크린샷)과 파일 이름·미디어 키는 직접 보지 않는다. 출력·로그는 개수, 용량, 성공·실패, 오류 코드만. 응답 원문은 코드로 구조만 센다.
- 재인증은 사람이 창에서 패스키·비밀번호로 해야 한다. 같은 browser-profile로 창을 띄우면 Google이 쿠키를 바꿔서, 그 전에 복사해 둔 cookies.txt로 돌던 받기가 `SessionExpired`로 끊긴다. 받는 중에는 창을 띄우지 않는다.
- 잠금 해제(`Pp2Xxe`)는 바꾸는 요청이다. 진짜 항목에 `--yes`로 돌리기 전에 사용자한테 확인받는다.

## 테스트

- 바꾸는 명령은 테스트 계정에서, gotohp로 만든 테스트 앨범에만 돌린다. 진짜 앨범에 `--yes`를 붙여 돌리지 않는다.
- 테스트 순서: albums → share → (웹 옵션 화면으로 설정 확인) → 로그인 없이 링크 열기 → unshare → 예전 링크 404 확인 → share → album-delete → `verify`로 사진이 남았는지 확인.
- README(한국어·영어)와 코드 맨 위 설명을 같이 고친다.
