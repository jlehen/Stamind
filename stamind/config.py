import os
import yaml
from typing import Any, Dict, Optional

from stamind.analytics.baselines import MIN_BASELINE_READINGS

# Which config file this process runs against; STAMIND_CONFIG is how a second athlete
# runs from the same checkout (ARCHITECTURE.md §9). Relative paths in the file resolve
# against its directory, or against `data_dir:` when set — either way an instance's state
# lives beside its config, never beside the code.
_DEFAULT_CONFIG_PATH = os.path.join(os.path.dirname(os.path.dirname(__file__)), "config.yaml")
CONFIG_PATH = os.path.abspath(
    os.path.expanduser(os.environ.get("STAMIND_CONFIG") or _DEFAULT_CONFIG_PATH))
CONFIG_DIR = os.path.dirname(CONFIG_PATH)

# Fallback when `llm.models` is missing or empty.
DEFAULT_LLM_MODEL = "google/gemini-3.8-flash"

class Config:
    """Manages application settings loaded from config.yaml and env variables."""

    def __init__(self) -> None:
        """Loads the config file. A file named by STAMIND_CONFIG must exist and parse
        (ARCHITECTURE.md §9); the default one may be missing, so a bare checkout runs."""
        self.data: dict[str, Any] = {}
        explicit = bool(os.environ.get("STAMIND_CONFIG"))
        if not os.path.exists(CONFIG_PATH):
            if explicit:
                raise SystemExit(f"STAMIND_CONFIG names a missing file: {CONFIG_PATH}")
            return
        try:
            with open(CONFIG_PATH, "r") as f:
                self.data = yaml.safe_load(f) or {}
        except Exception as e:
            if explicit:
                raise SystemExit(f"STAMIND_CONFIG file failed to load: {CONFIG_PATH} ({e})")
            # Spelled out rather than `output.warn`: output imports the journal, the journal
            # imports this module, and config load is what is running right now
            # (DESIGN_output_verbosity.md §3.5).
            print(f"Warning: failed to load config.yaml: {e}")

    def get(self, key: str, default: Any = None) -> Any:
        """The top-level value at `key`, or `default` when it is absent or None."""
        val = self.data.get(key)
        return val if val is not None else default

    def raw(self, *path: str) -> Any:
        """The literal value at a nested key path, or None when any level is absent.

        `get` cannot tell "absent" from "set to the default"; a setting that reports where
        its value came from has to (DESIGN_settings.md §3)."""
        node: Any = self.data
        for step in path:
            if not isinstance(node, dict):
                return None
            node = node.get(step)
            if node is None:
                return None
        return node

    @property
    def openrouter_api_key(self) -> Optional[str]:
        """Gets OpenRouter API Key. Prefers env variable over config.json."""
        key = os.environ.get("OPENROUTER_API_KEY")
        if not key or key == "YOUR_OPENROUTER_API_KEY":
            key = self.get("llm", {}).get("api_key")
        return key

    @property
    def google_calendar_id(self) -> Optional[str]:
        """Gets the target Google Calendar ID for training events."""
        return self.get("google", {}).get("calendar_id")

    @property
    def storage_bucket(self) -> Optional[str]:
        """The bucket the pages read their files from, or None when storage is not set up
        (DESIGN_miniapp_storage.md §3, §11)."""
        return self.get("google", {}).get("storage_bucket") or None

    @property
    def backup_bucket(self) -> Optional[str]:
        """The private bucket `data backup` uploads to, or None (README, "Backups")."""
        return self.get("google", {}).get("backup_bucket") or None

    @property
    def llm_models(self) -> list[str]:
        """The OpenRouter models this install may use, in display order; an entry is an
        identifier or a `model:` mapping, and none gives the built-in default alone
        (DESIGN_model_selection.md §1)."""
        models = []
        for entry in self.get("llm", {}).get("models") or []:
            identifier = entry.get("model") if isinstance(entry, dict) else entry
            if identifier and str(identifier).strip():
                models.append(str(identifier).strip())
        return models or [DEFAULT_LLM_MODEL]

    @property
    def default_llm_model(self) -> str:
        """The model used when nothing is stored in the database: first of `llm.models`."""
        return self.llm_models[0]

    @property
    def llm_request_timeout(self) -> int:
        """Seconds an OpenRouter request may run before it is aborted:
        `llm.request_timeout_seconds`, default 120."""
        return int(self.get("llm", {}).get("request_timeout_seconds", 120))

    @property
    def data_dir(self) -> str:
        """Base directory every relative path key resolves against: top-level `data_dir:`
        key, itself resolved against the config file's directory; absent, the config
        file's directory itself — the pre-`data_dir` rule, unchanged (ARCHITECTURE.md §9)."""
        prefix = self.get("data_dir")
        if not prefix:
            return CONFIG_DIR
        prefix = os.path.expanduser(str(prefix))
        return prefix if os.path.isabs(prefix) else os.path.join(CONFIG_DIR, prefix)

    def _resolve(self, path: str) -> str:
        """The one resolution rule for path keys: ~ expands, an absolute path is
        respected as written, a relative one lands in `data_dir` (ARCHITECTURE.md §9)."""
        path = os.path.expanduser(str(path))
        return path if os.path.isabs(path) else os.path.join(self.data_dir, path)

    @property
    def service_account_file(self) -> str:
        """Gets the service account file path. A relative path resolves against the
        instance's `data_dir` (the CONFIG_PATH rule above)."""
        return self._resolve(
            self.get("google", {}).get("service_account_file", "service_account.json"))

    @property
    def db_path(self) -> str:
        """The SQLite file this instance operates on: `database:`, default stamind.db,
        resolved against `data_dir` (ARCHITECTURE.md §9)."""
        return self._resolve(self.get("database") or "stamind.db")

    @property
    def science_dir(self) -> str:
        """The athlete's own science guidelines: `science_dir:`, default science/, resolved
        against `data_dir` (ARCHITECTURE.md §9)."""
        return self._resolve(self.get("science_dir") or "science")

    @property
    def logging_dir(self) -> str:
        """Root of the operator logs, the run journal and the LLM exchanges
        (DESIGN_logging.md §6): `logging.dir`, default logs/, resolved against `data_dir`."""
        return self._resolve(self.get("logging", {}).get("dir") or "logs")

    @property
    def llm_logs_dir(self) -> str:
        """Gets the directory where LLM interaction logs are stored."""
        return os.path.join(self.logging_dir, "llm_exchanges")

    @property
    def logging_level(self) -> str:
        """Lowest level that reaches the journal file: debug|info|warn|error, default
        info. `debug` turns on the swallowed-exception tier (DESIGN_logging.md §9)."""
        return str(self.get("logging", {}).get("level", "info")).strip().lower()

    @property
    def logging_retain_days(self) -> int:
        """Days of `logs/runs/*.jsonl` kept by the daily sweep. Default 90."""
        return int(self.get("logging", {}).get("retain_days", 90))

    @property
    def logging_retain_exchange_days(self) -> int:
        """Days of `logs/llm_exchanges/*.md` kept by the daily sweep. Default 90
        (DESIGN_logging.md §10)."""
        return int(self.get("logging", {}).get("retain_exchange_days", 90))

    @property
    def user_profile(self) -> dict[str, Any]:
        """The `user_profile` section. Trainable thresholds live in the benchmark logbook,
        not here (DESIGN_benchmark_workouts.md §3.4)."""
        return self.get("user_profile", {})

    @property
    def metrics_lookback_days(self) -> int:
        """Gets the number of days of metrics history to look at, defaulting to 15."""
        return self.get("coach", {}).get("metrics_lookback_days", 15)

    @property
    def adapt_terminal_window_days(self) -> int:
        """How close to a mesocycle's end counts as its terminal window, default 3
        (DESIGN_mesocycle_boundary.md §3, §4)."""
        return self.get("coach", {}).get("adapt_terminal_window_days", 3)

    @property
    def runway_warning_days(self) -> int:
        """How many days before and after the end of the scheduled workouts it is announced,
        default 7 (DESIGN_runway_nudge.md §7)."""
        return self.get("coach", {}).get("runway_warning_days", 7)

    @property
    def goals_lookback_days(self) -> int:
        """Gets the number of days into the past to look for preceding goals, defaulting to 90."""
        return self.get("coach", {}).get("goals_lookback_days", 90)

    @property
    def workout_generation_span_days(self) -> int:
        """Gets the default number of days to generate workouts for, defaulting to 28."""
        raw = self.get("coach", {}).get("workout_generation_span_days", 28)
        return int(raw)

    @property
    def strength_recent_days(self) -> int:
        """How many recent strength days the strength history shows and the naming answers
        are ranked over, defaulting to 8 (DESIGN_strength_tracking.md §8)."""
        return int(self.get("strength", {}).get("recent_days", 8))

    @property
    def strength_habit_after(self) -> int:
        """How many times a departure from the prescription happens before the strength
        planner treats it as a habit, defaulting to 2 (DESIGN_strength_tracking.md §9)."""
        return int(self.get("strength", {}).get("habit_after", 2))

    @property
    def replan_displaced_load_pct(self) -> float:
        """Percent of a typical week's planned load a constraint must displace to propose a
        replan, default 50 (DESIGN_constraints.md §7)."""
        return float(self.get("coach", {}).get("replan_displaced_load_pct", 50))

    @property
    def threshold_replan_pct(self) -> float:
        """Relative drift (percent) a threshold may move from the plan's value before
        `config_changed` flags the plan stale, default 5 (DESIGN_benchmark_workouts.md §3.3)."""
        return float(self.get("coach", {}).get("threshold_replan_pct", 5.0))

    @property
    def replan_rest_span_days(self) -> int:
        """Days a `rest` constraint must span to propose a replan whatever load it displaces,
        default 3 (DESIGN_constraints.md §7)."""
        return int(self.get("coach", {}).get("replan_rest_span_days", 3))

    @property
    def long_constraint_days(self) -> int:
        """How many days, both ends counted, make a constraint long enough to be asked about
        before it ends, and how long one written with no end date lasts (default 14,
        DESIGN_constraint_ending.md §2, §4)."""
        return int(self.get("coach", {}).get("long_constraint_days", 14))

    @property
    def learning_confidence_thresholds(self) -> dict[str, int]:
        """Distinct net supporting weeks to reach `moderate` and `established`; the other
        levels are fixed (DESIGN_evidence_based_confidence.md §3)."""
        raw = self.get("learning_confidence_thresholds") or {}
        return {
            "moderate": int(raw.get("moderate", 3)),
            "established": int(raw.get("established", 5)),
        }

    @property
    def minor_activity_load_threshold(self) -> float:
        """Load below which an activity is minor, default 25: it breaks no rest day and
        shows as minor rather than unplanned."""
        return float(self.get("coach", {}).get("minor_activity_load_threshold", 25.0))

    @property
    def rpe_divergence_ratio(self) -> float:
        """RPE-implied load ÷ measured load above which an activity's load is taken from
        its RPE (ARCHITECTURE.md §12). Default 1.5."""
        return float(self.get("coach", {}).get("rpe_divergence_ratio", 1.5))

    @property
    def adherence_tolerance(self) -> dict[str, float]:
        """Bounds of the dynamic +/- tolerance band for the duration/workload
        adherence comparison (adherence.py): `easy_pct` at planned loads <=
        `low_load`, `hard_pct` at loads >= `high_load`, linearly interpolated
        between. Looser for easy sessions (small absolute swings read large in %),
        tighter for hard ones. Under `coach:`."""
        raw = self.get("coach", {}).get("adherence_tolerance") or {}
        return {
            "easy_pct": float(raw.get("easy_pct", 0.50)),
            "hard_pct": float(raw.get("hard_pct", 0.15)),
            "low_load": float(raw.get("low_load", 20.0)),
            "high_load": float(raw.get("high_load", 100.0)),
        }

    @property
    def learning_staleness_days(self) -> dict[str, int]:
        """Days a learning may go unreinforced before it goes dormant and earns a
        one-level staleness demotion, per confidence level (db/learnings.py). The
        tunable sibling of `learning_confidence_thresholds`. Overridable via the
        top-level `learning_staleness_days` map."""
        raw = self.get("learning_staleness_days") or {}
        return {
            "tentative": int(raw.get("tentative", 21)),
            "moderate": int(raw.get("moderate", 60)),
            "established": int(raw.get("established", 180)),
        }

    @property
    def analysis_staleness_days(self) -> int:
        """Days the cached reconstruction may lag today before `plan generate` says so
        (DESIGN_backward_evaluation.md §5)."""
        return int(self.get("analysis_staleness_days", 14))

    # --- Garmin direct-pull knobs (see DESIGN_garmin_direct_pull.md §13) ---
    @property
    def garmin_email(self) -> Optional[str]:
        """Garmin Connect login email. Read from config.yaml only — credentials are
        kept out of the environment (config.yaml is gitignored)."""
        return self.get("garmin", {}).get("email")

    @property
    def garmin_password(self) -> Optional[str]:
        """Garmin Connect password. Read from config.yaml only (see garmin_email)."""
        return self.get("garmin", {}).get("password")

    @property
    def garmin_token_dir(self) -> str:
        """Where garminconnect keeps its tokens: `garmin.token_dir`, default .garminconnect,
        resolved against `data_dir` (DESIGN_garmin_direct_pull.md §11)."""
        return self._resolve(self.get("garmin", {}).get("token_dir") or ".garminconnect")

    @property
    def data_refresh_minutes(self) -> int:
        """Minutes within which reads reuse the cache rather than pull Garmin or sync the
        Calendar signals: top-level `refresh_minutes`, default 120."""
        return int(self.get("refresh_minutes", 120))

    @property
    def garmin_mutable_days(self) -> int:
        """Trailing days a forward-refresh re-fetches for late-finalizing data (default 3)."""
        return int(self.get("garmin", {}).get("mutable_days", 3))

    @property
    def garmin_backfill_prompt_days(self) -> int:
        """Backward-gap size above which a backfill is surfaced as a command rather than
        run automatically; also gates interior gaps (default 30)."""
        return int(self.get("garmin", {}).get("backfill_prompt_days", 30))

    @property
    def garmin_initial_backfill_days(self) -> int:
        """Range used to build the cold-start backfill command (default 90)."""
        return int(self.get("garmin", {}).get("initial_backfill_days", 90))

    @property
    def garmin_throttle_seconds(self) -> float:
        """Default sleep between Garmin API calls; --sleep overrides on `data pull`
        (default 0.2)."""
        return float(self.get("garmin", {}).get("throttle_seconds", 0.2))

    @property
    def hr_zone_coverage_min(self) -> float:
        """Share of an activity's duration in a known HR zone below which hrTSS is not
        trusted (ARCHITECTURE.md §12). Default 0.5: in the author's history aerobic sessions
        sit at 0.77 or more and low-intensity ones under 0.3."""
        return float(self.get("garmin", {}).get("hr_zone_coverage_min", 0.5))

    @property
    def garmin_poll_minutes(self) -> float:
        """How often the bot looks for a new activity between the morning and the evening
        time; 0 turns it off. Under `garmin:`, default 15."""
        return float(self.get("garmin", {}).get("poll_minutes", 15))

    @property
    def min_activity_minutes(self) -> float:
        """Shortest activity worth a claim about its missing effort data: an undercount
        marker (DESIGN_intensity_distribution.md §11) or an RPE warning or reminder
        (ARCHITECTURE.md §15). Default 15."""
        return float(self.get("garmin", {}).get("min_activity_minutes", 15))

    @property
    def hours_load_floor(self) -> float:
        """Load per hour above which an activity's or a session's time counts in the week's
        hours; default 10, an hour at RPE 1 (DESIGN_progress_timeline.md §7.1)."""
        return float(self.get("garmin", {}).get("hours_load_floor", 10))

    @property
    def zone_coverage_display_min(self) -> float:
        """Share of a sport's duration in a known zone below which its weekly row marks
        itself incomplete, default 0.8; a display bar, not `hr_zone_coverage_min`
        (DESIGN_intensity_distribution.md §9.6)."""
        return float(self.get("garmin", {}).get("zone_coverage_display_min", 0.8))

    @property
    def zone_coverage_display_min_by_sport(self) -> Dict[str, float]:
        """Per-sport overrides of the bar above, over `intensity.COVERAGE_MIN_BY_SPORT`,
        keyed by canonical sport."""
        raw = self.get("garmin", {}).get("zone_coverage_display_min_by_sport") or {}
        return {str(k).strip().lower(): float(v) for k, v in raw.items()}

    # --- PMC time constants, config-backed under `garmin:`. Non-default values are
    # experimental; calibration caveat in config_template_full.yaml and
    # DESIGN_pmc_fitness_fatigue.md §3.4. ---
    def _load_window_days(self, key: str, default: int) -> int:
        """A `garmin:` window in days, validated positive: a non-positive value would crash
        recompute or store nonsense. Fail loud at read time."""
        v = int(self.get("garmin", {}).get(key, default))
        if v <= 0:
            raise ValueError(
                f"config garmin.{key} must be a positive number of days, got {v}"
            )
        return v

    @property
    def pmc_ctl_days(self) -> int:
        """CTL (fitness) EWMA time constant τ, in days — the classic 42-day Coggan
        constant (garmin.py, DESIGN_pmc_fitness_fatigue.md §3). Under `garmin:`. Default 42."""
        return self._load_window_days("pmc_ctl_days", 42)

    @property
    def pmc_atl_days(self) -> int:
        """ATL (fatigue) EWMA time constant τ, in days — the classic 7-day Coggan
        constant (garmin.py). Under `garmin:`. Default 7."""
        return self._load_window_days("pmc_atl_days", 7)

    @property
    def baseline_days(self) -> int:
        """Days before each morning that its resting HR, HRV and sleep baselines average
        over (garmin/derived.py, ARCHITECTURE.md §15). Under `garmin:`. Default 40, and at
        least MIN_BASELINE_READINGS, or no day could ever earn a baseline."""
        v = self._load_window_days("baseline_days", 40)
        if v < MIN_BASELINE_READINGS:
            raise ValueError(
                f"config garmin.baseline_days must be at least {MIN_BASELINE_READINGS} days "
                f"(a metric needs {MIN_BASELINE_READINGS} readings in the window), got {v}"
            )
        return v

    @property
    def calendar_signal_tag(self) -> str:
        """The tag a daily-signal Calendar event carries; the external syncer must write
        the same one (DESIGN_calendar_signal_ingest.md §4)."""
        return self.get("google", {}).get("calendar_signal_tag", "stamind-context")

    @property
    def high_intensity_rpe_threshold(self) -> int:
        """Gets the RPE threshold above which an activity is considered high intensity."""
        return int(self.get("coach", {}).get("high_intensity_rpe_threshold", 8))

    @property
    def high_intensity_tss_threshold(self) -> float:
        """Gets the TSS threshold above which an activity is considered high intensity."""
        return float(self.get("coach", {}).get("high_intensity_tss_threshold", 120.0))

    @property
    def signal_days_lookahead(self) -> int:
        """The look-ahead `k` in mornings around each signal episode, also the gap that
        merges two runs into one, default 3 (DESIGN_quantitative_signal_impact.md §3)."""
        return int(self.get("coach", {}).get("signal_days_lookahead", 3))

    @property
    def signal_days_min_days(self) -> int:
        """The fewest signal-days, not episodes, a metric needs before the coach sees its
        rows, default 1 (DESIGN_quantitative_signal_impact.md §5)."""
        return int(self.get("coach", {}).get("signal_days_min_days", 1))

    @property
    def telegram_bot_token(self) -> Optional[str]:
        """Telegram bot token used by the chat front-end (stamind_bot.py).

        Prefers the TELEGRAM_BOT_TOKEN env variable over config.yaml so the secret
        can be injected at runtime; returns None when neither is set."""
        token = os.environ.get("TELEGRAM_BOT_TOKEN")
        if not token:
            token = self.get("telegram", {}).get("bot_token")
        return token or None

    @property
    def telegram_allowed_chat_ids(self) -> list[int]:
        """Telegram chat IDs allowed to drive the bot — the single-user allowlist.

        An empty list means *no one* is authorized (the bot refuses every message);
        the operator must add their own chat id. Non-integer entries are ignored."""
        raw = self.get("telegram", {}).get("allowed_chat_ids") or []
        ids = []
        for entry in raw:
            try:
                ids.append(int(entry))
            except (TypeError, ValueError):
                continue
        return ids

    @property
    def telegram_command_timeout(self) -> int:
        """Seconds a CLI command the bot started may stay silent before it is killed.
        Default 180."""
        return int(self.get("telegram", {}).get("command_timeout_seconds", 180))

    @property
    def telegram_prompt_timeout(self) -> int:
        """Seconds the bot waits for an answer to a prompt before it cancels the command.
        Default 300."""
        return int(self.get("telegram", {}).get("prompt_timeout_seconds", 300))

    @property
    def telegram_send_retry_seconds(self) -> float:
        """Seconds the bot retries a Telegram call Telegram failed to answer; 0 turns it
        off. Default 180 (DESIGN_telegram_send_retry.md §3)."""
        return float(self.get("telegram", {}).get("send_retry_seconds", 180))

    @property
    def telegram_operator_name(self) -> str:
        """What the companion calls the human who runs the CLI (DESIGN_render_persona.md
        §5)."""
        name = str(self.get("telegram", {}).get("operator_name", "") or "").strip()
        return name or "the person who set this up for you"


# Singleton instance
config = Config()
