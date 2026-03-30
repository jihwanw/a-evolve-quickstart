#!/usr/bin/env python3
"""Full A-Evolve evolution loop test with MCP-Atlas."""
import logging, sys, os, shutil, time, json
from pathlib import Path

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    stream=sys.stdout,
)
for n in ("botocore","urllib3","httpcore","httpx",
          "strands.models","strands.tools","strands.telemetry"):
    logging.getLogger(n).setLevel(logging.WARNING)
log = logging.getLogger("evolve")

sys.path.insert(0, "/home/ubuntu/a-evolve")
os.environ["AWS_DEFAULT_REGION"] = "us-west-2"
os.environ["EVAL_USE_LITELLM"] = "false"

import agent_evolve as ae
from agent_evolve.benchmarks.mcp_atlas import McpAtlasBenchmark
from agent_evolve.agents.mcp import McpAgent
from agent_evolve.agents.mcp.mcp_client import McpClientWrapper
from agent_evolve.config import EvolveConfig
from agent_evolve.engine.loop import EvolutionLoop
from agent_evolve.algorithms.skillforge import AEvolveEngine

# --- Config ---
config = EvolveConfig(
    evolver_model="us.anthropic.claude-opus-4-6-v1",
    max_cycles=3,
    batch_size=3,
    holdout_ratio=0.2,
    evolve_prompts=True,
    evolve_skills=True,
    evolve_memory=True,
    evolve_tools=True,
    egl_threshold=0.05,
    egl_window=3,
)

# --- Workspace setup ---
seed = Path("/home/ubuntu/a-evolve/seed_workspaces/mcp")
work = Path("/home/ubuntu/a-evolve/evolution_workdir/mcp")
if work.exists():
    shutil.rmtree(work)
shutil.copytree(seed, work)
log.info("Workspace ready: %s", work)

# --- Connect to MCP-Atlas container ---
client = McpClientWrapper(base_url="http://localhost:1984")
tools = client.list_tools()
log.info("MCP-Atlas connected: %d tools", len(tools))

# --- Benchmark (Bedrock eval) ---
bm = McpAtlasBenchmark(
    shuffle=True,
    eval_model_id="us.anthropic.claude-sonnet-4-20250514-v1:0",
    eval_region="us-west-2",
    use_litellm=False,
)

# --- Agent with shared MCP client ---
class EvolveMcpAgent(McpAgent):
    """McpAgent that uses the shared MCP client."""
    def solve(self, task, shared_client=None):
        return super().solve(task, shared_client=self.shared_client)

agent = EvolveMcpAgent(
    workspace_dir=work,
    model_id="us.anthropic.claude-opus-4-6-v1",
    region="us-west-2",
    max_tokens=16384,
    shared_client=client,
)

# --- Evolution engine ---
engine = AEvolveEngine(config)

# --- Run evolution loop ---
log.info("=" * 60)
log.info("Starting A-Evolve evolution loop")
log.info("Model: %s", config.evolver_model)
log.info("Cycles: %d, Batch: %d", config.max_cycles, config.batch_size)
log.info("=" * 60)

loop = EvolutionLoop(agent, bm, engine, config)
t0 = time.time()

try:
    results = loop.run(cycles=config.max_cycles)
    elapsed = time.time() - t0
    log.info("=" * 60)
    log.info("EVOLUTION COMPLETE in %.1fs", elapsed)
    log.info("Final score: %.3f", results.final_score)
    log.info("Converged: %s", results.converged)
    log.info("Cycles: %d", len(results.cycle_records))
    for i, rec in enumerate(results.cycle_records, 1):
        log.info("  Cycle %d: score=%.3f mutated=%s", i, rec.score, rec.mutated)
except Exception as e:
    import traceback
    elapsed = time.time() - t0
    log.error("Evolution failed after %.1fs: %s", elapsed, e)
    traceback.print_exc()
finally:
    client.close()

# --- Show evolved workspace ---
log.info("=" * 60)
log.info("Evolved workspace contents:")
for p in sorted(work.rglob("*")):
    if p.is_file() and ".git" not in str(p):
        log.info("  %s (%d bytes)", p.relative_to(work), p.stat().st_size)
log.info("DONE")
