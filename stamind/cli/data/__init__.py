"""The `data` command family, one module per job: `cache` (the local Garmin cache), `show` (the
cached rows as tables or CSV), `analysis` (what the model made of past training), `backup` and
`publish`. `parser` binds each handler, so `stamind_cli` imports only `add_data_parser`.
"""
