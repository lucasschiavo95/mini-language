FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONNOUSERSITE=1
WORKDIR /opt/mini
COPY mini.py /opt/mini/
COPY mini_runtime/ /opt/mini/mini_runtime/
COPY sandbox/entry.py sandbox/policy.json /opt/mini/sandbox/
USER 65534:65534
WORKDIR /tmp
ENTRYPOINT ["python", "-I", "-B", "/opt/mini/sandbox/entry.py"]
