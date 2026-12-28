# Semantic PR: desloppify/adopt-desloppify

<!-- otto-facts:start -->
facts = 1
upstream = "ba13079ab5b0853b065d1ddc88cfbc67e0e00199"
chunk = "466aa9a97d7c28c8129112eaa5af644c88ce7545dba7559ec0667d3985e25ca9"
changed = ["state/policy.toml"]
stale = ["otto/adaptations.py", "otto/pack_cli.py", "otto/views.py"]
<!-- otto-facts:end -->

pack = "desloppify"
semantic = "adopt-desloppify"
packet_digest = "a2e07054b5faf9e3281a18c6b3993dcbff3c4bf218097101e8042f82e0b9e5af"
triggers = ["select"]
spans = [{ after = "# --- the otto-dev workspace's adoption of this scope -------------------------\n#\n# Adopted by `otto-dev` when it selected the `desloppify` pack; the matching\n# answer to the pack's `deslop-policy` binding is tracked at\n# `bindings/desloppify/answer.json`. The zones, weights and threshold above are\n# adopted unchanged, so scores stay comparable with the pack's measured\n# baseline; the one carried exception is the accepted wont-fix recorded in that\n# answer. A later change here is an approved measured rebaseline, never a silent\n# re-score.\n", before = "", end = 1464, format = "toml", key = "desloppify/adopt-desloppify/witness-1/1/1", start = 0, target = "state/policy.toml" }]
