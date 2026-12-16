<p align="center"><img src="assets/hero.ko.png" alt="Blender를 12번 죽여도 프레임은 하나도 잃지 않아요. 실측." width="100%"></p>

<p align="center"><a href="README.md">🇬🇧 English</a></p>

<h1 align="center">💥 렌더 도중 Blender를 12번 죽였는데<br>144프레임이 전부 나왔어요 (시간 +16%)</h1>

<h3 align="center">긴 Blender 렌더를 이어 받을 수 있는 이미지 시퀀스로 돌리는 파이썬 파일 하나예요.<br>실제 Blender 5.3에서 무작위로 죽여서 잰 값이에요 (시뮬레이션 아님).</h3>

<br>

<table align="center"><tr>
<td align="center" width="33%"><h2>🎞️ 144 / 144</h2><b>프레임 전부 있음, 누락 0, 중복 0</b><br><sub>48프레임 × 3회, 회마다 무작위 킬 4번</sub></td>
<td align="center" width="33%"><h2>⏱️ +16%</h2><b>정상 렌더 대비 평균 시간</b><br><sub>84초 대신 97초 (4번 죽는 데 +13초)</sub></td>
<td align="center" width="33%"><h2>🔁 약 3초</h2><b>한 번 죽을 때 드는 시간</b><br><sub>Blender 재시작 + 렌더 중이던 한 프레임</sub></td>
</tr></table>

<p align="center"><a href="#-설치">🚀 설치</a> · <a href="#-결과">📊 결과</a> · <a href="#%EF%B8%8F-작동-방식">⚙️ 작동 방식</a> · <a href="#%EF%B8%8F-한계">⚠️ 한계</a></p>

<p align="center"><img src="assets/fig2.ko.png" alt="그림 2 킬 4번 뒤 모든 프레임이 있음" width="100%"></p>

<p align="center"><img src="assets/demo.gif" alt="2번 죽은 렌더에서 살아남은 48프레임 데모" width="60%"><br><sub>두 번 죽인 렌더(<code>--chaos</code>)가 끝까지 만든 데모 장면 48프레임이에요. 코드로만 만든 장면이라 외부 자료가 없어요.</sub></p>

## 전후 비교

<p align="center"><img src="assets/before-after.ko.png" alt="전후 비교" width="100%"></p>

같은 24프레임 장면을 두 번 렌더했어요. 왼쪽은 중간에 한 번 죽은 일반 `blender -a`, 오른쪽은 일부러 2번 죽인 `safe_render.py`로 프레임이 모두 남았어요. 둘 다 실제 Blender 실행이고 `python analysis/before_after.py --blender <blender 경로>`로 만들어요.

## 🤔 왜 만들었나요

5시간째에 죽는 6시간짜리 렌더(드라이버 리셋, 메모리 부족, 멈춤)는 밤샘을 날리는 흔한 이유예요. mp4로 바로 렌더하면 한 번 죽을 때 파일이 깨지고요. `safe_render.py`는 PNG 프레임을 묶음(chunk) 단위로 렌더해서, 다시 시작해도 빠진 프레임부터 이어가요.

| 문제 | `safe_render.py`가 하는 일 |
|---|---|
| Blender가 죽음 | 다음 묶음은 처음 빠진 프레임부터. 0바이트·잘린·완전 검은 프레임은 먼저 지워요 |
| Blender가 멈춤 | `--stall`초 동안 새 프레임이 없으면 감시자가 강제 종료해요 |
| 오래 돌면 메모리 누수 | 묶음(`--chunk`프레임)마다 새 Blender 프로세스를 띄워요 |
| GPU를 다른 프로그램이 씀 | `--need-mb`만큼 VRAM이 비길 때까지 기다려요. 공유 잠금 파일 `--lock`은 선택이에요 |
| 한 프레임이 계속 실패 | 재시도 사다리: 보통 → 저메모리 프로필 → CPU(Cycles) → 포기하고 기록 |
| 장면 준비가 오래 걸림 | `--build script.py`로 한 번만 만들고 `checkpoint.blend`로 저장해요 |
| "이어받기가 진짜 되나요?" | `--chaos`가 일부러 Blender를 죽여 줘요 |

## 🚀 설치

<p align="center"><img src="assets/terminal.gif" alt="2번 죽이는 chaos 실행과 pytest" width="88%"></p>

의존 패키지는 없어요 (Pillow는 선택이고, 있으면 완전 검은 프레임도 걸러요). Blender 위치는 `--blender` 옵션이나 `BLENDER` 환경 변수로만 알려줘요.

```sh
git clone https://github.com/Cray5TP/blender-safe-render
cd blender-safe-render
export BLENDER=/path/to/blender          # PowerShell: $env:BLENDER = "C:\path\to\blender.exe"

# 내 파일
python safe_render.py --blend scene.blend --out frames --start 1 --end 240 --chunk 30

# 스크립트로 장면을 만들고 체크포인트로 한 번 저장
python safe_render.py --build make_scene.py --out frames --end 240

# 충돌 시험: Blender를 무작위 시각에 3번 죽이고 시퀀스가 완성되는지 확인
python safe_render.py --build examples/demo_scene.py --out out --end 48 --chunk 8 \
    --engine CYCLES --device CPU --need-mb 0 --chaos 9 --chaos-kills 3 --chaos-seed 1
```

프레임은 `frames/f_0001.png …`, 로그는 `frames/safe_render.jsonl`에 남아요. 모든 프레임이 있을 때만 종료 코드가 0이에요. 같은 명령을 다시 실행하면 이어서 해요.

## 📊 결과

실제 Blender 5.3.0, CPU로 돌린 Cycles, 코드로 만든 장면(`examples/demo_scene.py`: 움직이는 구 9개, 변위 바닥, 96샘플, 640×360), 48프레임, 묶음 8프레임. Ryzen 9 7950X3D, Windows, 2026-12-14에 쟀어요. 정상 실행 2번, 그다음 회마다 무작위 시각에 4번 죽이는 chaos 실행 3번(`--chaos 9 --chaos-kills 4 --chaos-seed 1..3`)이에요. `python analysis/bench.py --blender …`로 다시 잴 수 있고(약 10분), 원본 수치는 [analysis/results.json](analysis/results.json)에 있어요.

- chaos 3번 모두 **누락 0, 중복 0** (각 48/48 PNG, "중복"은 바이트가 같은 파일 두 개). 킬 12번이 각각 잘린 프레임을 하나씩 남겼고 12개 모두 찾아서 다시 렌더했어요.
- **시간:** 정상 실행은 81.2초·86.0초(평균 83.6초), chaos 실행은 100.1·96.6·93.2초로 각각 +16.5·+13.0·+9.6초(+11~+20%)예요. Blender는 6번 대신 9번 실행됐어요.
- **한 번 죽을 때:** 2.4~4.1초. 대부분 Blender 시작과 장면 로딩, 그리고 렌더 중이던 프레임이에요.

<table><tr>
<td width="50%"><img src="assets/fig1.ko.png" alt="그림 1 실행별 소요 시간"><br><sub><b>그림 1</b> 소요 시간: 정상 2번 대 킬 4번 3번 (+10~+16초).</sub></td>
<td width="50%"><img src="assets/fig3.ko.png" alt="그림 3 킬 한 번당 비용"><br><sub><b>그림 3</b> 킬 한 번당 추가 시간: 2.4·3.2·4.1초.</sub></td>
</tr><tr>
<td colspan="2"><img src="assets/fig2.ko.png" alt="그림 2 프레임 격자"><br><sub><b>그림 2</b> chaos 실행별 최종 시퀀스: 48/48 프레임, 누락 0, 중복 0.</sub></td>
</tr></table>

테스트: `python -m pytest`는 18개예요 (오프라인 17개 + 실제 헤드리스 Blender 1개, Blender가 없으면 건너뜀). 묶음 계획, 재시도 사다리, 이어받기 판정(기존·0바이트·잘린·검은 프레임), 가짜 Blender와 가짜 시계로 돌린 감시자, 옵션 해석, 잠금 파일을 확인해요.

## ⚙️ 작동 방식

```
build(선택) ─► checkpoint.blend
반복:  나쁜 프레임 삭제 ─► 빠진 프레임 목록 ─► 프로세스·잠금·VRAM 대기
       ─► blender -b -a  -s 처음_빠진_프레임 -e +chunk   (덮어쓰기 끔, 자리표시 켬, PNG)
       ─► 감시자가 --poll초마다: 새 프레임? 멈춤? chaos 킬 시각?
       ─► 렌더 중이던 프레임 하나만 실패 1회로 셈. 사다리 한 칸당 3회
끝:    요약 한 줄, 빠진 게 없을 때만 종료 코드 0
```

알아둘 옵션: `--engine CYCLES|EEVEE`, `--device OPTIX|CUDA|CPU`, `--expr "python"`(렌더 전에 Blender 안에서 실행, 예: 샘플 수 변경), `--max-tries`, `--avoid-process NAME`(반복 가능: 게임 등이 실행 중이면 시작하지 않음, 기본은 빈 목록), `--lock PATH`(공유 잠금 파일, 기본은 꺼짐).

## ⚠️ 한계

- **컴퓨터 1대, 장면 1개, chaos 3번**이에요. +16%는 Blender 시작과 장면 로딩 시간에 달려 있어요. 무거운 장면은 한 번 죽을 때 더 들고, 프레임 하나가 몇 분 걸리는 렌더는 최대 한 프레임만 잃어요.
- 킬은 `Popen.kill()`(강제 종료)이에요. 감독 프로그램에는 충돌이 이렇게 보여요. 실제 GPU 드라이버 리셋, 디스크 가득 참, 정전은 시험하지 않았어요.
- 데모는 **CPU** Cycles예요. VRAM 대기, OPTIX 경로, GPU→CPU 대체 로직은 코드와 가짜(mock) 테스트로만 확인했고 실제 GPU 충돌로는 재지 않았어요. VRAM은 `nvidia-smi`로 읽어요 (NVIDIA만, 다른 GPU는 대기를 건너뜀).
- 결과가 바이트 단위로 같지는 않아요. 같은 장면을 정상 실행 2번 한 PNG가 0/48개만 일치했어요 (Cycles CPU 스레딩). "정상 렌더와 같다"는 눈으로 같다는 뜻이에요.
- 저메모리 프로필로 다시 렌더된 프레임은 샘플이 적어서 조금 더 거칠어요.
- PNG 시퀀스만 만들어요. 영상으로 묶는 건 `ffmpeg` 등으로 직접 하세요.
- 제가 개인적으로 쓰던 버전과 다른 점: 실패 횟수를 묶음 안의 안 건드린 프레임 전부가 아니라 렌더 중이던 프레임에만 매겨요. 그러지 않으면 연달아 3번 죽을 때 멀쩡한 장면이 저메모리 프로필로 내려가요.

## ⭐ 도움이 됐다면

별을 눌러 주시면 다른 사람이 찾기 쉬워요. 본인 환경의 충돌 수치를 이슈로 남겨 주셔도 좋아요.

## 📄 라이선스

MIT, [LICENSE](LICENSE) 참고. 외부 자료는 담지 않았어요 ([CREDITS.md](CREDITS.md)).
