# f1tenth_sym

ROS 2 Humble용 F1TENTH 시뮬레이터. 이 레포 하나로 동작하며 `f1tenth_gym`, `f1tenth_gym_ros` 설치가 필요 없다.

- 차량 동역학(single-track, RK4)은 [f1tenth_gym](https://github.com/f1tenth/f1tenth_gym)의 모델을 가져오고, 타이어 힘에 그립 한계를 넣었다. LiDAR와 충돌 판정은 정확하게 다시 만들었다
- 토픽 이름은 `f1tenth_gym_ros`와 같아서 기존 알고리즘 노드를 그대로 쓸 수 있다. `topics:=car`로 켜면 실차 드라이버와 같은 토픽만 나와서 Cartographer 같은 위치 추정까지 시험할 수 있다
- GUI에는 지금 실제로 발행되고 있는 토픽만 그 이름 그대로 나온다
- 시뮬 화면의 **Watch car**(실차 관전) 탭에 Jetson의 `ROS_DOMAIN_ID`를 적으면 실차 주행을 같은 화면으로 본다
- 시뮬 화면의 **rosbag 재생** 탭에 bag 폴더를 끌어다 놓으면 영상처럼 돌려 보고 한 프레임씩 끊어 볼 수 있다
- 실행하면 전용 창이 바로 열린다. 2D와 3D, 영어와 한국어를 지원하고 인터넷이 없어도 된다

```
알고리즘 노드 ⇄ ROS 2 토픽 ⇄ f1tenth_sym (시뮬레이터 + 웹 서버) ⇄ WebSocket ⇄ GUI 창
```

## 설치

준비물은 **Ubuntu 22.04**와 **ROS 2 Humble**이다. 처음 한 번만 순서대로 실행한다. 워크스페이스 경로가 다르면 `~/sim_ws`를 바꿔서 쓴다.

**1. 빌드 도구**

```bash
sudo apt update && sudo apt install -y git python3-colcon-common-extensions python3-rosdep
```

**2. 레포 받기**

```bash
mkdir -p ~/sim_ws/src && cd ~/sim_ws/src && git clone https://github.com/tenmeneat/f1tenth_sym.git
```

**3. 필요한 패키지** (`rosdep`을 처음 쓰는 PC라면 `sudo rosdep init`을 먼저 한 번 실행한다)

```bash
source /opt/ros/humble/setup.bash && rosdep update && cd ~/sim_ws && rosdep install -i --from-paths src --rosdistro humble -y
```

**4. 빌드**

```bash
source /opt/ros/humble/setup.bash && cd ~/sim_ws && colcon build --symlink-install
```

## 실행

```bash
source /opt/ros/humble/setup.bash && source ~/sim_ws/install/setup.bash && ros2 launch f1tenth_sym sim.launch.py
```

잠시 뒤 창이 열린다. 첫 실행은 코드 컴파일 때문에 10초 이상 걸릴 수 있다. 끄려면 창을 닫거나 터미널에서 `Ctrl+C`를 누른다.

명령은 이것 하나이고, 창 왼쪽 위의 탭으로 모드를 고른다.

| 탭 | 용도 | 하는 법 |
|---|---|---|
| **Simulator** (시뮬레이터) | 내 알고리즘 시험. 처음 열리는 화면 | 왼쪽에서 토픽 체크 → [알고리즘 노드](#2-내-알고리즘-연결하기) 실행 → **Start** |
| **Rosbag replay** (rosbag 재생) | 녹화를 다시 보며 디버깅 | bag 폴더를 창에 끌어다 놓기 ([자세히](#rosbag-재생-디버깅)) |
| **Watch car** (실차 관전) | 실차 주행 보기 | 차의 `ROS_DOMAIN_ID` 입력 → **Connect** ([아래](#실차-관전-연결)) |

### 실차 관전 연결

1. 차(Jetson)에서 번호를 확인한다. 비어 있으면 0이다.

```bash
echo $ROS_DOMAIN_ID
```

2. PC 터미널의 번호는 **차와 다르게** 둔다. 시뮬레이터의 가짜 센서 값이 실차에 들어가지 않게 하는 것이다. 예를 들어 차가 0이면 실행하기 전에 아래를 입력한다. 시뮬에 붙이는 알고리즘 노드의 터미널도 같은 번호여야 한다.

```bash
export ROS_DOMAIN_ID=1
```

3. PC를 차와 같은 네트워크에 연결하고 `RMW_IMPLEMENTATION`을 똑같이 맞춘다.
4. **Watch car** 탭에 1번에서 확인한 차의 번호를 넣고 **Connect**를 누른다.
5. 번호가 맞는데 아무것도 안 뜨면 공유기가 자동 검색(멀티캐스트)을 막는 것일 수 있다. 같은 탭의 **Car IP**(차 IP)에 차의 주소(차에서 `hostname -I`)를 넣고 다시 **Connect**를 누른다. 설정 파일이나 `export`는 필요 없고, 번호와 IP는 창이 기억한다. 이 칸은 Fast DDS(Humble 기본값)에서만 듣는다.

## 업데이트

```bash
source /opt/ros/humble/setup.bash && cd ~/sim_ws/src/f1tenth_sym && git pull && cd ~/sim_ws && rosdep install -i --from-paths src --rosdistro humble -y && colcon build --symlink-install
```

예전 맵이 목록에 남아 있으면 이 패키지의 빌드 결과만 지우고 다시 빌드한다.

```bash
source /opt/ros/humble/setup.bash && cd ~/sim_ws && rm -rf build/f1tenth_sym install/f1tenth_sym && colcon build --symlink-install
```

## 사용법

### 1. 화면에서 보기

처음에는 빈 화면이다. 왼쪽에서 볼 토픽을 체크한다. 보통 `/map`, `/scan`, `/ego_racecar/odom`부터 켠다.

| 하고 싶은 것 | 방법 |
|---|---|
| 출발, 일시정지 | **Start** / **Pause** 버튼, 또는 스페이스바 |
| 처음 자리로 | **Reset**. 다시 **Start**를 눌러야 출발한다 |
| 직접 운전 | `W` `A` `S` `D` 또는 방향키. **Start** 전에도 된다 |
| 차 옮기기 | **Place on map**의 **My car**를 누르고, 맵에서 놓을 곳을 눌러 앞쪽으로 끈다 |
| 상대 차, 장애물 | 오른쪽 **Opponent car**, **Obstacles** |
| 시점 바꾸기 | **2D** / **3D**, 휠로 확대, 끌어서 이동. 3D에서는 끌면 회전, 오른쪽 버튼으로 끌면 이동 |
| 패널 너비 | 패널 옆 세로 막대를 끈다. 두 번 누르면 기본값 (창 너비 1080px 이상) |
| 한국어로 보기 | 오른쪽 아래 **Display**의 **Language** |

### 2. 내 알고리즘 연결하기

시뮬레이터를 켠 채로 다른 터미널에서 평소처럼 알고리즘 노드를 실행하고, GUI에서 **Start**를 누른다. 차는 **Start** 전까지 `/drive`를 무시한다.

| 알고리즘이 | 토픽 | 타입 |
|---|---|---|
| 받는 것 | `/scan` | `sensor_msgs/LaserScan` |
| 받는 것 | `/ego_racecar/odom` | `nav_msgs/Odometry` |
| 보내는 것 | `/drive` | `ackermann_msgs/AckermannDriveStamped` |

알고리즘 없이 연결만 확인하려면 이 명령을 켜고 **Start**를 누른다. 차가 1 m/s로 직진한다.

```bash
ros2 topic pub -r 20 /drive ackermann_msgs/msg/AckermannDriveStamped "{drive: {speed: 1.0}}"
```

**왼쪽 토픽 목록은 지금 ROS 2에서 실제로 발행 중인 토픽이다.** 정해 둔 목록이 아니라 1초마다 새로 확인한다.

- 알고리즘 노드가 토픽을 발행하면 목록에 생기고, 노드를 끄면 사라진다. 구독만 하는 토픽은 나오지 않는다
- 토픽 위에 마우스를 올리면 메시지 타입과 발행한 노드가 나온다
- `/tf`, `/clock` 같은 내부용이나 분류되지 않은 토픽은 목록에 바로 나오지 않는다. 위쪽 검색창에서 찾는다
- `Path`, `Marker` 같은 타입은 맵 위에 그리고, 나머지는 값으로 보여준다. 직접 만든 메시지 타입은 GUI를 켜는 PC에도 빌드하고 `source`해야 값이 보인다

### 3. 실차 고장 재현

오른쪽 **Faults**(고장 재현)에서 켠다. 전부 기본값은 꺼짐이고 **내 차**에만 적용된다. 하나라도 켜져 있으면 위쪽 상태 표시에 `Faults on`이 뜬다.

| 항목 | 재현하는 상황 | 시뮬에서 하는 일 |
|---|---|---|
| `/drive` timeout | 알고리즘이 멈추거나 느려짐 | 정한 시간 동안 `/drive`가 없으면 목표 속도 0, 조향은 그대로. 실차 `ackermann_mux`는 0.2초 |
| Command delay | 계산·통신 지연 | `/drive`를 정한 시간 뒤에 적용 |
| LiDAR delay | 드라이버·통신 지연 | `/scan`을 늦게 발행. stamp는 찍은 시각 |
| Speed error | ERPM 게인 오차 | 실제 속도 = 명령 × (1 + 오차). `topics:=car`의 `/odom`은 명령한 대로 달렸다고 잰다 |
| Steering offset | 서보 영점 오차 | 실제 바퀴 = 명령 + 오프셋. `/odom`의 회전은 명령 조향으로 계산 |
| Stop LiDAR scan | LiDAR 드라이버 종료, USB 빠짐 | `/scan` 발행 중단 |
| Stop odometry | VESC 드라이버 종료 | `gym`: `/ego_racecar/odom`(과 `localization_topic`) 중단. `car`: `/odom` 중단 |
| Stop car position TF | 위치 TF 끊김 | `gym`: `map → ego_racecar/base_link` 중단. `car`: `odom → base_link` 중단 |

- 화면의 차 위치와 속도는 시뮬레이터의 진짜 값이라 odom이나 TF를 끊어도 계속 보인다. LiDAR 스캔은 끊으면 화면에서도 사라진다. 지연은 화면의 스캔에는 적용하지 않는다
- 타임아웃은 "목표 속도 0"까지만 흉내 낸다. 실차가 관성으로 구르는지 바로 제동하는지는 VESC 설정에 따라 다르다
- 지연과 타임아웃은 시뮬 시간 기준이고 해상도는 10 ms다
- 매번 켠 채로 시작하려면 [config/sim.yaml](config/sim.yaml)의 `faults`에 적는다 (끊기 3개는 GUI에서만)
- **Reset**이나 맵을 바꿔도 켜 둔 고장은 유지된다. **Turn all faults off**로 끈다

### 4. 우리 차 제원 넣기

레포 안의 `config/sim.yaml`을 직접 고치면 업데이트할 때 충돌한다. 복사해서 고치고 `config`로 지정한다.

```bash
cp ~/sim_ws/src/f1tenth_sym/config/sim.yaml ~/my_car.yaml
```

```bash
ros2 launch f1tenth_sym sim.launch.py config:=$HOME/my_car.yaml
```

`vehicle`의 숫자는 `4.0`처럼 소수점을 붙여 쓴다. 정수로 쓰면 타입 오류로 시뮬레이터가 켜지지 않는다.

#### 무게와 무게중심 (코너웨이트)

평평한 곳에서 네 패드의 높이를 같게 두고, 배터리와 LiDAR까지 주행할 때 상태로 올린다. 차를 한 번 눌렀다 놓은 뒤에 읽는다. `L`은 앞축과 뒤축 사이 거리(m), 무게는 kg이다.

| 넣을 값 | 계산 |
|---|---|
| `m` | 앞왼쪽 + 앞오른쪽 + 뒤왼쪽 + 뒤오른쪽 |
| `lf` | `L` × (뒤 두 바퀴 합) / `m` |
| `lr` | `L` × (앞 두 바퀴 합) / `m` |

예: `L` 0.330, 앞 0.92 + 0.93, 뒤 0.94 + 0.95 → `m` 3.74, `lf` 0.167, `lr` 0.163

무게중심 높이 `h`는 뒤를 들어서 잰다. 서스펜션을 움직이지 않게 고정하고, 뒤 패드 두 개를 블록으로 `H`만큼 올린 다음(차가 구르지 않게 막는다), 앞 두 바퀴 합이 늘어난 양 `ΔW`를 읽는다.

`h` = 바퀴 반지름 + `ΔW` × `L` / (`m` × tan θ), θ = asin(`H` / `L`)

`ΔW`는 수십 g 정도라서 서스펜션이 움직이면 값이 크게 틀어진다.

#### 나머지

| 값 | 재는 방법 |
|---|---|
| `width`, `length` | 자 |
| `s_max`, `s_min` | 최대 조향으로 천천히 원을 돌고, 뒤축 중심이 그린 원의 반지름 `R`로 atan(`L` / `R`). 왼쪽(+)과 오른쪽(-)을 따로 잰다 |
| `mu` | 원을 돌며 속도를 올리다가 밀려나기 시작할 때, 한 바퀴 시간 `T`와 반지름 `R`로 (2π`R` / `T`)² / (9.81 × `R`). 바닥이 바뀌면 다시 잰다 |
| `I` | 재기 어려우면 0.04712 × (`m` / 3.74) × (`L` / 0.330)²로 어림한다 (추정치) |
| `lidar.mount` | x는 `base_link`부터 앞쪽 거리다. `topics:=gym`은 무게중심, `topics:=car`는 뒤축에서 잰다. `gym`에서 뒤축부터 잰 거리를 쓰려면 `lr`을 뺀다 |

관전 모드에서 그리는 차 크기는 [config/watch.yaml](config/watch.yaml)의 `vehicle`에 따로 있다.

### 5. 실행 옵션

```bash
ros2 launch f1tenth_sym sim.launch.py num_agents:=2 autostart:=true
```

| 옵션 | 기본값 | 뜻 |
|---|---|---|
| `map` | `ifac_roboracer` | `maps/` 안의 이름 또는 yaml의 절대 경로 |
| `num_agents` | `1` | 내 차를 포함한 차량 수 |
| `autostart` | `false` | `true`면 **Start** 없이 바로 `/drive`를 따른다 |
| `topics` | `gym` | `car`면 실차와 같은 토픽만 나온다 ([아래](#위치-추정까지-시험하기-topicscar)) |
| `window` | `true` | `false`면 창을 열지 않는다. `http://localhost:8080`을 브라우저로 열어서 본다 |
| `port` | `8080` | GUI가 쓰는 포트 |
| `host` | `127.0.0.1` | `0.0.0.0`이면 다른 PC에서도 `http://<이 PC의 IP>:8080`으로 열 수 있다. 인증이 없어서 같은 네트워크의 누구나 조작할 수 있다 |

`web_dir`, `maps_dir`, `localization_topic`, `cartographer_config`, `config`, `watch_config`도 있다. 전체 설정은 [config/sim.yaml](config/sim.yaml)에 있다.

### 안 될 때

| 증상 | 확인할 것 |
|---|---|
| `Package 'f1tenth_sym' not found` | 그 터미널에서 `source ~/sim_ws/install/setup.bash`를 했는지 |
| 창이 안 열림 | `sudo apt install python3-pyqt5.qtwebengine`. SSH처럼 화면이 없는 곳에서는 창 없이 돌고, 터미널에 나온 주소를 브라우저로 연다 |
| 화면이 비어 있음 | 왼쪽에서 토픽을 체크했는지 |
| 차가 안 움직임 | **Start**를 눌렀는지, `ros2 topic hz /drive`에 값이 나오는지 |
| 내 노드의 토픽이 안 보임 | 검색창에서 찾아보고, 두 터미널의 `ROS_DOMAIN_ID`가 같은지 |
| 실차가 멈출 때 화면의 차가 뒤로 움직임 | 관전 모드는 위치 추정이 보낸 위치를 그대로 그린다. 이때 속도 그래프가 0이면 위치 추정이 앞서 있던 위치를 되돌린 것이다. `speed_to_erpm_gain`과 `use_pose_extrapolator`를 확인한다. 속도가 음수면 VESC가 후진으로 재고 있는 것이다 |
| 시뮬 대신 관전 모드로 열림 | 다른 시뮬레이터나 실차, rosbag이 `/scan`을 발행 중이다. 끄거나 `ROS_DOMAIN_ID`를 다르게 한다. 팀원끼리 같은 네트워크에서 각자 켤 때도 서로 다르게 둔다 |

## rosbag 재생 (디버깅)

시뮬 화면 왼쪽 위의 **Rosbag replay**(rosbag 재생) 탭이다. `ros2 bag record`가 만든 폴더를 창에 끌어다 놓거나 경로를 적으면 열린다. 시뮬 탭에 끌어다 놓아도 된다.

```bash
ros2 bag record -o ~/bags/run1 /scan /drive /odom /tf /tf_static /map /ackermann_cmd
```

내 알고리즘의 토픽(레이싱 라인, 디버그 `Marker` 등)도 같이 녹화하거나, 다 담으려면 `-a`를 쓴다.

| 하는 일 | 방법 |
|---|---|
| 재생, 멈춤 | ▶ 버튼 또는 `Space`. 0.1배~4배 |
| 한 프레임씩 | \|◀ ▶\| 버튼 또는 `←` `→`. `Shift`를 누르면 10프레임 |
| 처음, 끝 | `Home`, `End` |
| 원하는 시각으로 | 아래 막대를 끌거나, 오른쪽 **Events**의 항목을 누른다 |
| 프레임 기준 | **One frame per**에서 토픽을 고른다 |

- **프레임 기준**: 기본은 `/scan` 한 번이 한 프레임이다. `/drive`로 바꾸면 알고리즘이 명령을 낼 때마다 멈추므로, 그 명령과 직전 스캔을 나란히 볼 수 있다
- 각 프레임은 그 시각까지 **녹화된** 메시지 중 토픽마다 가장 새것으로 그린다. 그래서 `/scan` 프레임에서 보이는 명령은 그 스캔이 아니라 앞 스캔에 대한 것이다. 0.5초 넘게 안 온 값은 관전 모드처럼 빈칸이 된다
- **Events**에는 위치가 튄 것, 신호가 끊기고 돌아온 것, 모터 오류, 시뮬 bag의 충돌이 시각과 함께 미리 채워진다. 막대의 빨간 눈금이 그 시점이다
- 토픽을 체크하면 지도에 그려지고, 그릴 수 없는 타입은 값으로 나온다. 전용 메시지는 GUI를 켜는 PC에도 빌드되어 있어야 한다
- 맵은 bag의 `/map`을 쓴다. 녹화에 없으면 **Setup → Map**에서 설치된 맵을 고른다
- 재생은 ROS에 아무것도 발행하지 않는다. 옆에서 돌고 있는 시뮬과 알고리즘에는 영향이 없다
- 실차 bag도 열 수 있다. `ros2 bag play`를 틀 필요가 없다
- 압축해서 녹화한 bag(`--compression-mode`)은 먼저 풀어야 한다. `.mcap`은 `ros-humble-rosbag2-storage-mcap`이 필요하다. 이미지 토픽은 읽지 않고, 이미지를 뺀 크기가 2 GB까지다
- 폴더 경로를 적는 것은 시뮬을 켠 PC에서만 된다. 다른 PC의 브라우저에서는 폴더를 끌어다 놓으면 복사해서 연다

## 관전 모드 (실차, rosbag)

따로 켜는 명령은 없다. 연결 순서는 [실차 관전 연결](#실차-관전-연결)에 있다.

- 관전하는 동안 시뮬레이터는 꺼진다. **Simulator** 탭을 누르면 처음 상태로 다시 켜진다 (차 위치, 장애물, 랩 기록은 남지 않는다)
- 시뮬레이터는 터미널의 `ROS_DOMAIN_ID`를 쓰고, 관전은 탭에 적은 번호를 쓴다. 터미널의 설정은 바뀌지 않는다
- 시뮬레이터는 가짜 `/scan`, `/map`, `/tf`를 발행해서 같은 번호의 차를 속인다. 같은 번호에서 `/scan`이 보이면 시뮬레이터 대신 관전 모드로 열리고, 시뮬 중에 나타나면 관전 모드로 넘어간다. `/scan`이 아직 안 나오는 차는 이렇게 걸러지지 않는다
- 관전할 때는 `ROS_LOCALHOST_ONLY=1`이 설정돼 있어도 끄고 연결한다
- 창을 닫으면 프로그램이 끝난다. 차에는 영향이 없다

관전만 하는 `ros2 launch f1tenth_sym watch.launch.py`도 그대로 있다. 아래의 `cartographer_config`, `pose_topic` 같은 인자를 명령으로 줄 때 쓴다. 탭으로 관전할 때 관전 설정을 바꾸려면 [config/watch.yaml](config/watch.yaml)을 복사해 고치고 `watch_config:=<파일>`로 켠다.

오른쪽 **Events**(이벤트)에는 위치가 튄 것, 위치·속도·LiDAR·VESC·`/drive` 신호가 끊기고 돌아온 것, 모터 오류, 초기 위치를 잡은 것이 시각과 함께 쌓인다. 이상하다 싶을 때 **Mark this moment**를 누르면 그 순간이 남는다. 같은 내용이 터미널과 ROS 로그(`~/.ros/log`)에도 `event ...`로 찍히고, `stamp`는 마지막 위치 메시지의 차 시각이라 rosbag에서 그 장면을 찾을 때 쓴다. 목록은 최근 200개까지이고 관전을 끄면 비워진다.

관전 모드에는 차를 움직이거나 멈추는 기능이 없다. 차에 보내는 것은 GUI의 **Set initial pose**로 잡은 위치 하나뿐이다. 달리는 중에 쓰면 추정 위치가 튀어서 조향도 튈 수 있으니 차를 세우고 쓴다.

| 위치 추정 | Set initial pose가 하는 일 | 찍은 위치의 오차 |
|---|---|---|
| MCL (AMCL, `particle_filter`) | `/initialpose` 발행 | 보내기 전에 라이다를 맵에 맞춰 보정한다. 남은 오차는 달리기 시작하면 MCL이 줄인다 |
| Cartographer | 돌던 trajectory를 끝내고 그 위치에서 새로 시작 | 보내기 전에 라이다를 맵에 맞춰 보정한다 |

보정은 찍은 곳에서 약 0.6 m 안의 위치와 모든 방향을 찾는다. 앞뒤가 똑같이 생긴 복도처럼 라이다로 구분할 수 없는 곳에서는 끈 방향을 따르니 차 앞쪽으로 끈다. 라이다가 돌아간 채로 달려 있으면 그 각도가 `/tf_static`에 있어야 한다.

Cartographer에서는 GUI를 켜는 PC에 `cartographer_ros_msgs`가 있어야 하고, 설정 파일(`.lua`)의 경로를 알아야 한다. 같은 PC에서 돌고 있으면 자동으로 찾는다. 차에서 돌고 있으면 **차 안의 경로**를 준다. 경로가 틀리면 Cartographer가 종료될 수 있으니 차를 켤 때 쓰는 파일과 똑같이 적는다.

```bash
ros2 launch f1tenth_sym watch.launch.py cartographer_config:=/차/안의/경로/localization.lua
```

라이다 드라이버만 켜도 된다. 위치 추정이 없으면 차 앞쪽을 위로 두고 라이다가 보는 그대로 그린다. 차가 맵의 어디에 있는지 모르는 상태라 맵은 숨긴다.

- `watch.launch.py`로 켤 때는 보는 PC의 `ROS_DOMAIN_ID`와 `RMW_IMPLEMENTATION`을 차와 똑같이 맞춘다
- 위치: `/tf`의 `map → … → base_link`를 따라간다. Cartographer, AMCL, slam_toolbox, `particle_filter`가 모두 이렇게 보낸다. TF가 없으면 `map` 프레임의 `Odometry`나 `PoseWithCovarianceStamped`를 찾아 쓰고, `pose_topic`을 주면 그 토픽만 쓴다
- 구독: `/odom`(실제 속도), `/scan`, `/ackermann_cmd`(차에 들어간 명령), `/drive`, `/teleop`, `/sensors/core`(배터리, 모터 오류), `/map`, `/tf_static`. `/scan`, `/map`, `/drive`, `/odom`이 없고 같은 타입의 토픽이 하나뿐이면 그것을 쓴다. 여러 개라 고를 수 없으면 `odom_topic`, `scan_topic`, `command_topic`, `drive_topic`, `map_topic` 인자로 정한다. 나머지는 [config/watch.yaml](config/watch.yaml)
- 실차에서는 정답 위치를 아무도 모른다. 위치 추정이 깨졌는지는 위치가 튄 횟수, 끊긴 시간, 라이다가 맵과 맞는 비율로 판단한다. 똑같이 생긴 복도로 잘못 잡히면 라이다도 맞아 보일 수 있다
- 차를 손으로 들어 옮기면 바퀴가 돌지 않아서 위치 추정이 이동을 모른다. 스캔이 맵과 어긋나 보이고 `LiDAR does not match the map`이 뜨면, 위치를 다시 잡은 뒤에 주행시킨다
- 차가 보낸 값만 보여준다. 끊긴 값은 빈칸이 되고, 재는 센서가 없는 값(실제 조향각, 미끄럼각, 충돌)은 항상 빈칸이다
- 위치 메시지에 `child_frame_id`가 없으면 라이다 위치로 본다(f1tenth `particle_filter`의 방식). 직접 만든 위치 추정 노드가 뒤축 위치를 보낸다면 `child_frame_id`를 `base_link`로 채우거나 `pose_frame:=base_link`로 실행한다
- 배터리와 모터 오류를 보려면 GUI를 켜는 PC에도 `vesc_msgs`가 빌드되어 있어야 한다
- 상대 차 검출, 레이싱 라인은 `Marker`, `Path` 토픽을 오버레이로 켜서 본다. 그릴 수 없는 타입은 값으로 보여주고, 전용 메시지는 GUI를 켜는 PC에도 빌드되어 있어야 한다
- 랩타임은 위치 메시지의 시각으로 잰다. 출발선은 처음 받은 차 위치이고, GUI나 `start_line` 설정으로 바꾼다. 위치가 튀거나 1초 넘게 끊기면 그 랩은 버린다
- 조향각, 미끄럼각, 충돌은 실차에서 측정하는 토픽이 없어 표시되지 않는다
- rosbag은 `ros2 bag play <폴더>`로 틀면 된다. 녹화할 때 위 토픽들이 들어 있어야 한다. 끊어 보며 디버깅하려면 [rosbag 재생 탭](#rosbag-재생-디버깅)을 쓴다

## 시뮬레이터 토픽

| 토픽 | 타입 | 방향 |
|---|---|---|
| `/scan`, `/opp_scan` | `LaserScan` | 발행 (100 Hz) |
| `/ego_racecar/odom`, `/opp_racecar/odom` | `Odometry` | 발행 (100 Hz) |
| `/ego_racecar/opp_odom`, `/opp_racecar/opp_odom` | `Odometry` (상대 차) | 발행 |
| `/ego_racecar/collision`, `/opp_racecar/collision` | `Bool` | 발행 |
| `/map`, `/tf`, `/tf_static`, `/clock` | | 발행 |
| `/drive`, `/opp_drive` | `AckermannDriveStamped` | 구독 |
| `/initialpose`, `/goal_pose` | ego / 상대 차 위치 지정 | 구독 |
| `/cmd_vel` | `Twist` (teleop_twist_keyboard) | 구독 |
| `/pause_sim` | `Bool` | 구독 |

세 번째 차부터는 번호가 붙는다: `/opp_drive2`, `/opp_scan2`, `/opp_racecar2/odom`, `/goal_pose2`.

`/clock`은 메시지 시각과 같은 값이라 `use_sim_time`을 켠 노드와 끈 노드를 섞어 써도 된다.

위치추정 노드 없이 돌리려면 `localization_topic:=/pf/pose/odom`을 준다. ego의 정답 위치가 그 토픽으로 나온다. 위치추정 노드를 함께 띄울 때는 쓰지 않는다 (같은 토픽에 두 노드가 발행하게 된다).

`/drive`를 아무도 발행하지 않고 `AckermannDriveStamped` 토픽이 하나만 있으면 ego는 그 토픽을 따라간다.

## 위치 추정까지 시험하기 (`topics:=car`)

기본값(`topics:=gym`)은 정답 위치를 TF로 알려주므로 위치 추정이 깨질 일이 없다. 위치 추정 노드를 함께 돌릴 때는 이렇게 켠다.

```bash
ros2 launch f1tenth_sym sim.launch.py topics:=car
```

- ego가 내보내는 것은 실차 드라이버와 같다: `/scan`(프레임 `laser`), `/odom`과 `odom → base_link`(바퀴 속도와 조향 명령으로 계산해서 실차처럼 밀린다), `base_link → laser`. `base_link`는 뒤축이다
- `/map`과 `map → base_link`는 내보내지 않는다. 위치 추정 노드나 map_server가 해야 한다
- 알고리즘은 추정한 위치만 보고 달린다. 추정이 틀리면 차도 틀리게 달리고, GUI에는 진짜 차와 알고리즘이 믿는 차가 함께 나온다
- 정답은 채점용으로 `/ego_racecar/odom`에만 나온다. 알고리즘이 이 토픽을 쓰면 안 된다
- `/initialpose`는 차를 옮기지 않는다. 위치 추정 노드에게 알려주는 토픽으로만 쓰인다. GUI의 **Set initial pose**는 차를 옮기고 같은 위치를 위치 추정에도 알린다. Cartographer에도 된다
- 오차는 위치 추정이 시뮬레이터와 같은 `map` 좌표를 쓸 때만 맞다. 같은 yaml에서 만든 맵을 쓴다. 새 맵을 만들 때는 원점이 출발한 자리가 되므로, 맵 yaml에 `start_pose: [0.17145, 0.0, 0.0]`을 넣어 뒤축을 (0, 0)에 두고 시작한다
- IMU 토픽은 없다. Cartographer는 `TRAJECTORY_BUILDER_2D.use_imu_data = false`로 쓴다
- 라이다 주기와 위치는 `lidar.rate_hz`, `lidar.mount`를 차에 맞춘다

Cartographer에서 `published_frame = "odom"`, `provide_odom_frame = false`로 쓰면 추정 위치가 실제보다 앞서 나온다. 2.5 m/s에서 약 9 cm였고, `use_pose_extrapolator = false`를 넣으면 약 1 cm로 줄었다 (ROS 2 Jazzy의 cartographer_ros에서 측정).

## 맵 추가

기본 맵은 `ifac_roboracer` 하나다. ROS map_server 형식의 yaml과 이미지를 `maps/`에 넣고 다시 빌드한다. 다른 폴더의 맵은 `map:=/절대/경로/map.yaml`로 바로 열 수 있다. 시작 위치를 정하려면 yaml에 `start_pose: [x, y, yaw]`를 추가한다. 없으면 (0, 0)에서 가장 가까운 빈 곳에서 시작한다.

GUI는 벽의 가장자리를 짙은 회색 덕트로 그린다. 덕트에서 트랙 쪽 면이 맵의 벽 경계와 같다. 화면에만 쓰는 모양이고, LiDAR와 충돌은 맵의 벽 칸으로 계산한다.

## GUI 고치기

GUI는 `web/`에 있고 빌드 과정이 없는 HTML, CSS, JS다. `web_dir:=<레포>/web`으로 실행하면 파일을 고치고 창에서 `F5`만 누르면 된다. 창은 Qt 5에 들어 있는 Chromium 87이라 그보다 새로운 CSS와 JS 문법은 쓸 수 없다. 다른 GUI를 붙이려면 `web_dir`에 그 폴더를 준다. 메시지 형식은 [docs/PROTOCOL.md](docs/PROTOCOL.md)에 있다

## 원본과 다른 점

- 스캔을 물리 스텝마다 한 번(100 Hz)만 발행한다. 원본은 같은 데이터를 250 Hz로 중복 발행한다
- 타이어 힘이 `mu` × 하중에서 막혀서, 빠르게 코너에 들어가면 바깥으로 밀린다. 한계 아래의 거동은 원본과 거의 같고, 미끄러지는 동안에는 속도가 줄어든다. 원본은 상한이 없다. `grip_limit: false`면 원본과 같다
- 조향이 명령한 각도에서 멈춘다. 원본은 명령 주변에서 ±0.016 rad씩 떨리고 최대 조향각을 넘는다
- 충돌은 차체 외곽선으로 판정한다. 원본은 LiDAR로만 판정해서 뒤쪽과 옆 뒷부분이 벽을 통과한다. 차는 닿은 자리에 서고, 반대로 움직이면 빠져나온다
- LiDAR 광선은 첫 번째 벽 칸까지의 정확한 거리다. 원본은 각도를 0.18° 단위로 자르고 얇은 벽을 건너뛸 수 있다
- `/map`에서 점유된 칸과 물리 엔진의 벽이 같다
- 메시지 시각의 간격이 물리 스텝(10 ms)과 정확히 같다. PC가 밀리면 따라잡고, 0.1초 넘게 밀리면 건너뛰면서 경고를 남긴다. 이 경고가 뜬 순간의 주행은 믿지 않는다
- 충돌해도 차의 방향이 유지된다. 원본 gym은 방향각까지 0으로 초기화한다
- 처음 켰을 때와 리셋한 뒤에는 Start를 누를 때까지 서 있는다 (`autostart:=true`면 바로 달린다)
- 위치를 옮기면 마지막 `/drive` 명령이 지워져 정지 상태로 시작한다
- RViz용 차량 모델(URDF)은 발행하지 않는다

## 모델의 한계

시뮬레이터에서 잘 달려도 실차에서 다를 수 있다.

- 코너링 강성(`C_Sf`, `C_Sr`)은 실차에서 잰 값이 아니다. 타이어 곡선도 한계까지 직선, 그 뒤는 평평한 단순한 모양이다
- 가속·제동과 코너링이 그립을 나눠 쓰지 않는다. 코너에서 세게 제동해도 옆 방향 그립이 그대로다
- 바퀴 회전을 계산하지 않아서 휠스핀과 잠김이 없다. 가속과 제동은 그립과 상관없이 명령을 따라간다
- 후진에는 그립 한계가 없다
- `topics:=gym`에서 `base_link`는 무게중심이다 (`f1tenth_gym_ros`와 같음). 실차와 `topics:=car`의 `base_link`는 뒤축이고, 두 점은 0.17 m 떨어져 있다
- 스캔 한 장은 한 순간에 찍힌다. 실제 라이다는 도는 동안 차가 움직여서 고속에서 스캔이 휜다
- 기본값에서는 센서와 조향의 통신 지연이 없다. [실차 고장 재현](#3-실차-고장-재현)에서 넣을 수 있다

## 라이선스

`f1tenth_sym/engine/dynamics.py`, `lidar.py`는 f1tenth_gym(MIT, [LICENSE.f1tenth_gym](LICENSE.f1tenth_gym))에서 가져왔다. `web/three.min.js`는 [three.js](https://threejs.org)(MIT, 파일 첫머리에 표시)다.
