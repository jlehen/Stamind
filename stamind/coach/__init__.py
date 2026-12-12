"""Sports-science coaching layer. The package re-exports nothing: import each submodule by
its path (AGENTS.md, Code style).

`formatting` (pure prompt helpers), `engine` (`CoachEngine`, the prompts and the model
call; tests patch `stamind.coach.engine.openrouter_client`), `service` (`CoachService` and
`coach_service`), `science/` (the shipped guidelines the prompts quote), `honoring`,
`proposals` with `revisions`, `picture` and `steps` (ARCHITECTURE.md §3). Every submodule
reads the one `stamind.config.config`, so a `patch.dict` on its `data` reaches them all.
"""
