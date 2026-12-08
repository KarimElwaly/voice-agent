FROM python:3.11-slim

ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 \
    ARZ_ESPEAK_ROOT=/opt/espeak/build DIZIONE_DATA=/opt/model/phonemizer \
    PYTHONPATH=/opt/model/code OMP_NUM_THREADS=1

RUN apt-get update && apt-get install -y --no-install-recommends \
    build-essential cmake pkg-config ca-certificates \
    && rm -rf /var/lib/apt/lists/*

RUN pip install --no-cache-dir torch==2.6.0 --index-url https://download.pytorch.org/whl/cpu \
    && pip install --no-cache-dir numpy soundfile fastapi "uvicorn[standard]" huggingface-hub

RUN python -c "from huggingface_hub import snapshot_download; snapshot_download('oddadmix/tiny-voca-neural-egyptian-code-switching', revision='715ae05ca2df62a1931221c3ef01fb72218eba0f', local_dir='/opt/model', allow_patterns=['code/*', 'phonemizer/*', 'espeak-ng-arz.tar.gz', '*.pt', 'LICENSE'])" \
    && mkdir -p /opt/espeak \
    && tar xzf /opt/model/espeak-ng-arz.tar.gz -C /opt/espeak \
    && cmake -S /opt/espeak -B /opt/espeak/build -DCMAKE_BUILD_TYPE=Release -DUSE_LIBPCAUDIO=OFF -DUSE_LIBSONIC=OFF -DUSE_MBROLA=OFF \
    && cmake --build /opt/espeak/build -j2

RUN python -c "import torch, tiny_voca_neural as t; torch.set_num_threads(1); m=t.load('/opt/model/tiny-voca-neural-egyptian-code-switching.pt'); t.speak(m, '\u0645\u0631\u062d\u0628\u0627', 'arzcs_female')"

COPY app.py /opt/app.py
WORKDIR /opt
CMD ["uvicorn", "app:app", "--host", "0.0.0.0", "--port", "8002"]
