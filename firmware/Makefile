# Build, flash, and test helper around arduino-cli + host C++ unit tests.
#
#   make test                             run laptop C++ unit tests (clang++)
#   make compile T=guide                  build merged StickS3 guide firmware
#   make compile T=skier                  build merged XIAO skier firmware
#   make upload  T=guide PORT=/dev/...    build + flash
#   make monitor PORT=/dev/...            serial monitor, Ctrl-C to quit
#   make flash   T=guide PORT=/dev/...    upload, then monitor
#   make all                              build guide, skier, and all t01-t06 bench tests
#   make ports                            list connected boards
#   make voices                           regenerate guide/voice_clips.h from code/voice/*.wav
#   make logs-pull                        download & decode StickS3 ski logs into firmware/logs/
#   make logs-info                        show StickS3 flash log usage & session count
#   make logs-sync                        sync laptop wall-clock time to StickS3 (optional)
#   make logs-clear                       erase StickS3 flash log after verifying download
#   make stick-cal                        guided stick matching test (7 targets; LITTLE=0.5 sets the gentle-steer x); saves to logs/stick_cal/
#   make stick                            live joystick viewer (circle + trail); add RAW=1 for raw values
#
# T names a field firmware (guide, skier) or a bench test (t01_board_check..t06_poc_skier).
# Sketches whose name contains "skier" build for the skier-side board (FQBN_SKIER),
# everything else for the M5StickS3 (FQBN_GUIDE).

CLI         ?= arduino-cli
CXX         ?= clang++
PORT        ?= $(firstword $(wildcard /dev/cu.usbmodem* /dev/ttyACM*))
BAUD        ?= 115200
T           ?= guide

FQBN_GUIDE  ?= m5stack:esp32:m5stack_sticks3
# Skier board: SKIER_BOARD=xiao (Seeed XIAO ESP32S3 + U.FL antenna, default)
# or SKIER_BOARD=qtpy (Adafruit QT Py ESP32-S3 No PSRAM).
SKIER_BOARD ?= xiao
FQBN_SKIER_qtpy := esp32:esp32:adafruit_qtpy_esp32s3_nopsram
FQBN_SKIER_xiao := esp32:esp32:XIAO_ESP32S3
FQBN_SKIER  ?= $(FQBN_SKIER_$(SKIER_BOARD))

SKETCH      := $(if $(wildcard $(T)/$(T).ino),$(T),tests/$(T))
FQBN        := $(if $(findstring skier,$(T)),$(FQBN_SKIER),$(FQBN_GUIDE))
BUILD       := build/$(T)-$(word 3,$(subst :, ,$(FQBN)))
SKETCHES    := guide skier $(notdir $(wildcard tests/t*))

VOICE_HDR   := guide/voice_clips.h
VOICE_WAVS  := $(wildcard ../code/voice/*.wav)
PREP        := $(if $(filter guide,$(T)),$(VOICE_HDR),)

.PHONY: compile upload monitor flash all ports test voices clean logs-pull logs-info logs-sync logs-clear stick stick-cal

$(VOICE_HDR): $(VOICE_WAVS) tools/gen_voice_header.py
	python3 tools/gen_voice_header.py

compile: $(PREP)
	$(CLI) compile --fqbn $(FQBN) --libraries libraries --build-path $(BUILD) --warnings default $(SKETCH)

define need_port
	@test -n "$(PORT)" || { echo "No USB serial port found (/dev/cu.usbmodem* or /dev/ttyACM*)."; \
	  echo "Plug in the board (hold its side button while plugging in to enter download mode), run 'make ports', or pass PORT=/dev/cu.xxx"; exit 1; }
endef

upload: compile
	$(need_port)
	$(CLI) upload --fqbn $(FQBN) --port $(PORT) --input-dir $(BUILD) $(SKETCH)

monitor:
	$(need_port)
	$(CLI) monitor --port $(PORT) --config baudrate=$(BAUD)

flash: upload monitor

all:
	@for t in $(SKETCHES); do echo "== $$t"; $(MAKE) --no-print-directory compile T=$$t || exit 1; done

ports:
	$(CLI) board list

test:
	@mkdir -p build/host
	$(CXX) -std=c++17 -Wall -Wextra -Werror -Ilibraries/SkiControl/src -Ilibraries/SkiLink/src -Ilibraries/GuideInputs/src tests/host/test_ski_control.cpp -o build/host/test_ski_control
	./build/host/test_ski_control

voices:
	python3 tools/gen_voice_header.py

logs-pull:
	python3 tools/pull_logs.py pull $(if $(PORT),--port $(PORT),)

logs-info:
	python3 tools/pull_logs.py info $(if $(PORT),--port $(PORT),)

logs-sync:
	python3 tools/pull_logs.py sync $(if $(PORT),--port $(PORT),)

stick:
	python3 tools/stick_view.py $(if $(PORT),--port $(PORT),) $(if $(RAW),--raw,)

stick-cal:
	python3 tools/stick_cal.py $(if $(PORT),--port $(PORT),) $(if $(ROUNDS),--rounds $(ROUNDS),) $(if $(LITTLE),--little-x $(LITTLE),)

logs-clear:
	python3 tools/pull_logs.py clear $(if $(PORT),--port $(PORT),)

clean:
	rm -rf build
