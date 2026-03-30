# A-Evolve Quickstart — EC2 + Bedrock 환경에서 A-Evolve 실행하기

Amazon A-Evolve를 EC2 인스턴스에서 실제로 동작시키기 위한 핸즈온 가이드입니다.
공식 README만으로는 부족한 환경 세팅, 트러블슈팅, 실행까지의 전체 과정을 다룹니다.

## 목차

1. [사전 준비](#1-사전-준비)
2. [EC2 인스턴스 생성](#2-ec2-인스턴스-생성)
3. [EC2 접속](#3-ec2-접속)
4. [Python 환경 구성](#4-python-환경-구성)
5. [A-Evolve 설치](#5-a-evolve-설치)
6. [Bedrock 연동 확인](#6-bedrock-연동-확인)
7. [MCP-Atlas Docker 컨테이너 실행](#7-mcp-atlas-docker-컨테이너-실행)
8. [A-Evolve 진화 루프 실행](#8-a-evolve-진화-루프-실행)
9. [트러블슈팅](#9-트러블슈팅)

---

## 1. 사전 준비

다음이 필요합니다:

- **AWS 계정** — Bedrock 모델 접근 권한이 활성화되어 있어야 합니다
- **AWS CLI 자격증명** — Access Key ID + Secret Access Key
- **Bedrock 모델 접근** — Claude Opus 4.6, Claude Sonnet 4 모델이 활성화되어 있어야 합니다
  - AWS 콘솔 → Bedrock → Model access에서 Anthropic Claude 모델들을 활성화하세요
- **EC2 키 페어** — `.pem` 파일 (인스턴스 생성 시 함께 만들 수 있습니다)

---

## 2. EC2 인스턴스 생성

AWS 콘솔 → EC2 → 인스턴스 시작

| 항목 | 권장 설정 |
|------|----------|
| AMI | Ubuntu 24.04 LTS |
| 인스턴스 유형 | `g5.xlarge` (GPU A10G 24GB) 또는 `m5.xlarge` (GPU 불필요 시) |
| 스토리지 | 100GB 이상 (Docker 이미지가 큼) |
| 리전 | `us-west-2` (Bedrock Claude 모델 가용 리전) |
| 보안 그룹 | SSH(22번 포트) 인바운드 허용 |
| 키 페어 | 새로 생성하거나 기존 `.pem` 파일 사용 |

> **참고:** A-Evolve 자체는 GPU가 필수는 아닙니다. LLM 호출은 Bedrock API를 통해 이루어지므로 CPU 인스턴스로도 동작합니다. 다만 Docker 컨테이너 실행과 병렬 처리를 위해 메모리 16GB 이상을 권장합니다.

---

## 3. EC2 접속

```bash
# 키 파일 권한 설정 (최초 1회)
chmod 400 your-key.pem

# SSH 접속
ssh -i your-key.pem ubuntu@<EC2_PUBLIC_IP>
```

접속이 안 되면:
- 보안 그룹에서 22번 포트가 열려 있는지 확인
- 키 파일 경로가 맞는지 확인
- 인스턴스가 "실행 중" 상태인지 확인

---

## 4. Python 환경 구성

Ubuntu 24.04는 시스템 Python에 직접 패키지를 설치할 수 없습니다 (PEP 668).
반드시 가상환경(venv)을 만들어야 합니다.

```bash
# venv 패키지 설치 (Ubuntu 24.04에서는 기본 미포함)
sudo apt update
sudo apt install -y python3.12-venv python3-full

# 가상환경 생성 및 활성화
python3 -m venv ~/a-evolve-env
source ~/a-evolve-env/bin/activate

# pip 업그레이드
pip install --upgrade pip
```

> **주의:** `pip install` 시 `externally-managed-environment` 에러가 나면 venv를 활성화하지 않은 것입니다. 반드시 `source ~/a-evolve-env/bin/activate`를 먼저 실행하세요.

---

## 5. A-Evolve 설치

```bash
# 레포 클론
git clone https://github.com/A-EVO-Lab/a-evolve.git ~/a-evolve
cd ~/a-evolve

# 전체 의존성 설치 (venv 활성화 상태에서)
pip install -e ".[all,dev]"
```

설치 확인:

```bash
python3 -c "import agent_evolve as ae; print(dir(ae)); print('OK')"
```

`Evolver`, `BaseAgent`, `EvolveConfig` 등이 출력되면 성공입니다.

### 코드 버그 수정 (2026년 3월 기준)

현재 버전에서 `skillforge` 엔진의 `build_evolution_prompt()` 함수에 파라미터 불일치 버그가 있습니다. 엔진이 `trajectory_only`, `max_skills` 등의 파라미터를 전달하지만 함수가 이를 받지 못합니다.

수정 방법:

```bash
# agent_evolve/algorithms/skillforge/prompts.py 파일에서
# build_evolution_prompt 함수의 시그니처에 다음 파라미터를 추가합니다

sed -i 's/    evolve_tools: bool = False,/    evolve_tools: bool = False,\n    trajectory_only: bool = False,\n    max_skills: int = 5,\n    solver_proposed: bool = False,\n    prompt_only: bool = False,\n    protect_skills: bool = False,/' agent_evolve/algorithms/skillforge/prompts.py
```

수정 확인:

```bash
grep -A 10 "def build_evolution_prompt" agent_evolve/algorithms/skillforge/prompts.py
```

`trajectory_only`, `max_skills` 등이 파라미터에 포함되어 있으면 성공입니다.

---

## 6. Bedrock 연동 확인

### AWS 자격증명 설정

```bash
aws configure
# AWS Access Key ID: <입력>
# AWS Secret Access Key: <입력>
# Default region name: us-west-2
# Default output format: json
```

### Bedrock API 호출 테스트

```bash
source ~/a-evolve-env/bin/activate
python3 -c "
import boto3
client = boto3.client('bedrock-runtime', region_name='us-west-2')
response = client.converse(
    modelId='us.anthropic.claude-sonnet-4-20250514-v1:0',
    messages=[{'role': 'user', 'content': [{'text': 'Say hello'}]}],
    inferenceConfig={'maxTokens': 10}
)
print(response['output']['message']['content'][0]['text'])
print('Bedrock OK')
"
```

`Hello`와 `Bedrock OK`가 출력되면 성공입니다.

에러가 나면:
- `AccessDeniedException` → Bedrock 콘솔에서 Claude 모델 접근을 활성화하세요
- `InvalidSecurityToken` → `aws configure`로 자격증명을 다시 설정하세요
- `ResourceNotFoundException` → 리전이 `us-west-2`인지 확인하세요

---

## 7. MCP-Atlas Docker 컨테이너 실행

MCP-Atlas 벤치마크를 실행하려면 Docker 컨테이너가 필요합니다. 이 컨테이너 안에 36개 MCP 서버와 126개 도구가 들어있습니다.

### Docker 설치 확인

```bash
docker --version
```

Docker가 없으면:

```bash
sudo apt install -y docker.io
sudo usermod -aG docker $USER
# 로그아웃 후 다시 접속해야 docker 명령이 sudo 없이 동작합니다
exit
# 다시 SSH 접속
```

### MCP-Atlas 이미지 다운로드 및 실행

```bash
# 이미지 다운로드 (약 5~10분 소요)
docker pull ghcr.io/scaleapi/mcp-atlas:latest

# 컨테이너 실행
docker run -d --name mcp-atlas -p 1984:1984 ghcr.io/scaleapi/mcp-atlas:latest
```

### 서비스 준비 확인

컨테이너 내부의 MCP 서버들이 모두 초기화되는 데 약 30초~1분이 걸립니다.

```bash
# 로그 확인 — "Uvicorn running on http://0.0.0.0:1984"가 보이면 준비 완료
docker logs mcp-atlas 2>&1 | tail -5

# API 테스트
curl -s -X POST http://localhost:1984/list-tools | python3 -c "
import sys, json
tools = json.load(sys.stdin)
print(f'{len(tools)} tools available')
"
```

`126 tools available`이 출력되면 성공입니다.

> **참고:** MCP-Atlas의 일부 도구(Brave Search, GitHub, Slack 등)는 별도 API 키가 필요합니다. API 키 없이도 Wikipedia, 지도, 파일시스템, 날씨 등 20개 이상의 도구는 바로 사용 가능합니다.

---

## 8. A-Evolve 진화 루프 실행

### 실행 스크립트 준비

이 레포의 `run_evolve.py`를 EC2에 복사합니다:

```bash
# 이 레포를 클론하거나, run_evolve.py를 직접 다운로드
git clone https://github.com/jihwanw/a-evolve-quickstart.git ~/a-evolve-quickstart
cp ~/a-evolve-quickstart/run_evolve.py ~/run_evolve.py
```

### 실행

진화 루프는 시간이 오래 걸리므로 (사이클당 수십 분) `tmux`를 사용합니다. SSH 연결이 끊겨도 프로세스가 유지됩니다.

```bash
source ~/a-evolve-env/bin/activate
cd ~/a-evolve

# tmux 세션 생성 및 실행
tmux new-session -d -s evolve \
  'source ~/a-evolve-env/bin/activate && cd ~/a-evolve && python3 -u ~/run_evolve.py > ~/evolve_output.log 2>&1'

# 로그 실시간 확인
tail -f ~/evolve_output.log
```

> **중요:** `tmux`를 사용하지 않고 직접 실행하면, SSH 연결이 끊길 때 프로세스도 함께 종료됩니다. 우리가 실제 테스트에서 이 문제를 겪었습니다. `nohup`도 SSH 세션 종료 시 프로세스가 죽는 경우가 있어서 `tmux`를 권장합니다.

### 실행 결과 확인

```bash
# 진행 상황 확인
tail -20 ~/evolve_output.log

# tmux 세션 상태 확인
tmux has-session -t evolve && echo "실행 중" || echo "종료됨"

# 진화된 워크스페이스 확인
ls -la ~/a-evolve/evolution_workdir/mcp/skills/
```

진화가 성공하면 `skills/` 디렉토리에 새로운 `SKILL.md` 파일들이 생성됩니다.

---

## 9. 트러블슈팅

우리가 실제 세팅 과정에서 겪은 문제들입니다.

### `externally-managed-environment` 에러

```
error: externally-managed-environment
```

Ubuntu 24.04부터 시스템 Python에 직접 패키지 설치가 차단됩니다. 반드시 venv를 사용하세요.

```bash
python3 -m venv ~/a-evolve-env
source ~/a-evolve-env/bin/activate
```

### `python3.12-venv` 패키지 없음

```
The virtual environment was not created successfully because ensurepip is not available.
```

```bash
sudo apt install -y python3.12-venv python3-full
```

### `build_evolution_prompt() got an unexpected keyword argument 'trajectory_only'`

skillforge 엔진의 코드 버그입니다. [5. A-Evolve 설치](#5-a-evolve-설치) 섹션의 버그 수정 부분을 참고하세요.

### MCP-Atlas 컨테이너 연결 실패

```
ConnectionRefusedError: [Errno 111] Connection refused (localhost:1984)
```

- Docker 컨테이너가 실행 중인지 확인: `docker ps`
- 컨테이너 로그 확인: `docker logs mcp-atlas`
- 서비스 초기화에 30초~1분이 걸립니다. 잠시 기다린 후 재시도하세요

### SSH 끊기면 프로세스 종료

진화 루프는 수십 분~수시간이 걸립니다. 반드시 `tmux`를 사용하세요.

```bash
# tmux 세션 생성
tmux new-session -d -s evolve 'your-command-here'

# 세션에 다시 접속
tmux attach -t evolve

# 세션에서 빠져나오기 (프로세스는 계속 실행)
# Ctrl+B, D
```

### Bedrock `AccessDeniedException`

AWS 콘솔 → Bedrock → Model access에서 다음 모델들이 활성화되어 있는지 확인하세요:
- Anthropic Claude Opus 4.6
- Anthropic Claude Sonnet 4

### LiteLLM 관련 에러

A-Evolve의 MCP-Atlas 벤치마크는 기본적으로 LiteLLM + Gemini를 평가 모델로 사용합니다. Bedrock만 사용하려면 환경변수를 설정하세요:

```bash
export EVAL_USE_LITELLM=false
```

---

## 파일 설명

| 파일 | 설명 |
|------|------|
| `run_evolve.py` | A-Evolve 진화 루프 실행 스크립트. MCP-Atlas 벤치마크 + Bedrock Claude Opus 4.6 사용 |
| `README.md` | 이 문서 |

---

## 참고 자료

- [A-Evolve GitHub (원본)](https://github.com/A-EVO-Lab/a-evolve)
- [A-Evolve 논문 (arXiv)](https://arxiv.org/abs/2602.00359)
- [MCP-Atlas 벤치마크 (Scale AI)](https://scale.com/leaderboard/mcp_atlas)
- [Amazon Bedrock 문서](https://docs.aws.amazon.com/bedrock/)

---

## 라이선스

MIT License — A-Evolve 원본과 동일
