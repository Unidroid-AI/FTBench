# A stand-in for the Isaac sandbox: same mounts, environment and status contract, no simulator.
# It talks brain-comm to the real policy container, then behaves as fake.json in the bundle says.
ARG BASE=ftbench/brain-minimal:dev
FROM ${BASE}
COPY fake_sandbox.py /opt/fake_sandbox.py
ENTRYPOINT ["python", "/opt/fake_sandbox.py"]
