"""Has the plan been overtaken by its own inputs, and does that matter?

`plan_inputs.py` hashes the inputs; this is the judgment on top: which differences to tell
the athlete, the diffs, the coach's verdict and the `plan keep` stamp
(DESIGN_plan_staleness.md). The wording is `cli/staleness.py`; nothing here prints but the
aside for a verdict call that could not be made.
"""
import hashlib
import json
from typing import Any, Dict, List, Optional

from stamind import plan_inputs
from stamind.config import config
from stamind.output import aside
from stamind.plan_inputs import (
    _SCIENCE_CHANGED, _profile_change_reason, _snapshot_profile,
    _snapshot_records, _snapshot_science, athlete_science_documents,
    changed_science_documents, plan_profile, profile_diff_text, records_diff_text,
    science_diff_text,
)
from stamind.coach.proposals import PlanFingerprints
from stamind.clock import today_str as _today_str


class StalenessMixin:
    def _get_config_snapshot(self) -> str:
        """JSON of the threshold anchors now, kept on the macrocycle for `config_changed`."""
        return json.dumps(self.effective_thresholds(), sort_keys=True)

    def _get_profile_snapshot(self) -> str:
        """JSON of the plan-shaping profile fields, kept on the macrocycle
        (DESIGN_plan_staleness.md §5)."""
        return json.dumps(plan_profile(), sort_keys=True)

    def _get_science_snapshot(self) -> str:
        """JSON `{filename: text}` of the athlete's science documents, kept on the macrocycle; the
        text, since the verdict call reads the diff (DESIGN_plan_staleness.md §11)."""
        return json.dumps(athlete_science_documents(), sort_keys=True)

    def _science_reasons(self, macro: Dict[str, Any]) -> List[str]:
        """Whether the athlete's science documents have moved since `macro` was
        generated (§11). A plan carrying no snapshot cannot be held to one."""
        old_docs = _snapshot_science(macro.get('science_snapshot'))
        if old_docs is None:
            return []
        changed = changed_science_documents(old_docs)
        if not changed:
            return []
        return [f"{_SCIENCE_CHANGED}: {', '.join(changed)}"]

    def _threshold_reasons(self, macro: Dict[str, Any]) -> List[str]:
        """Each threshold anchor that moved past `coach.threshold_replan_pct` since `macro` was
        generated (DESIGN_benchmark_workouts.md §3.3, §3.5). A kind new since the snapshot is
        skipped, a vanished one counts, and `e1rm` never does (DESIGN_intensity_distribution.md
        §10)."""
        snapshot_raw = macro.get('config_snapshot')
        if not snapshot_raw:
            return []
        try:
            old_thresholds = json.loads(snapshot_raw)
        except (ValueError, TypeError):
            return []

        current = self.effective_thresholds()
        tolerance = config.threshold_replan_pct / 100.0
        reasons: List[str] = []
        for key in sorted(set(old_thresholds) | set(current)):
            if key == 'e1rm':
                continue
            old_val, new_val = old_thresholds.get(key), current.get(key)
            if old_val is None:
                continue  # newly recorded kind — joins drift-checking from the next plan
            if new_val is None:
                reasons.append(f"{key} was removed")
                continue
            if old_val and abs(new_val - old_val) / abs(old_val) > tolerance:
                pct = (new_val - old_val) / old_val * 100.0
                reasons.append(f"{key} changed {old_val:g} → {new_val:g} ({pct:+.1f}%)")
        return reasons

    def config_changed(self, macro: Dict[str, Any]) -> Optional[str]:
        """A readable reason when a plan-shaping input moved since `macro` was generated, else None.
        Five axes: the plan-shaping profile fields, the threshold anchors, the goals, the
        `replan = 1` constraints and the athlete's science documents (DESIGN_plan_staleness.md
        §11). Every reason is collected, not the first alone (DESIGN_plan_change_continuity.md
        §6.5)."""
        reasons: List[str] = []
        if macro.get('config_hash') != plan_inputs.plan_config_hash():
            reasons.append(_profile_change_reason(macro.get('profile_snapshot')))
        reasons.extend(self._threshold_reasons(macro))
        reasons.extend(self._plan_input_reasons(macro))
        reasons.extend(self._science_reasons(macro))
        return "; ".join(reasons) if reasons else None

    def _plan_input_reasons(self, macro: Dict[str, Any]) -> List[str]:
        """Whether the goals or the plan-shaping constraints moved since `macro` was generated
        (DESIGN_plan_change_continuity.md §6.5). `all_constraints_snapshot` is display only."""
        reasons: List[str] = []
        objectives = self._db.upcoming_objectives()
        # A hash the plan does not carry cannot be held to: there is nothing to compare
        # against, the same reading the profile snapshot gets above.
        if self._goals_changed(macro, objectives):
            reasons.append("goals changed")
        replan_constraints = [
            c for c in self._db.get_constraints(_today_str())
            if c.get('replan')
        ]
        stored_constraints = macro.get('constraints_hash')
        if (stored_constraints and stored_constraints
                != plan_inputs.constraints_hash(replan_constraints)):
            reasons.append("plan-shaping constraints changed")
        return reasons

    def _goals_still_ahead(self, macro: Dict[str, Any]) -> Optional[List[Dict[str, Any]]]:
        """The goals `macro` was generated from, without those whose date has passed
        since, or None when the plan carries no snapshot. A date that passes is not an
        edit (DESIGN_plan_staleness.md §12)."""
        old_goals = _snapshot_records(macro.get('goals_snapshot'))
        if old_goals is None:
            return None
        today = _today_str()
        return [g for g in old_goals if str(g.get('target_date')) >= today]

    def _goals_changed(self, macro: Dict[str, Any], objectives: List[Dict[str, Any]]) -> bool:
        """Whether the goals have been edited since `macro` was generated (§12)."""
        stored_goals = macro.get('goals_hash')
        if not stored_goals or stored_goals == plan_inputs.goals_hash(objectives):
            return False
        still_ahead = self._goals_still_ahead(macro)
        if still_ahead is None:
            return True
        return still_ahead != plan_inputs.clean_goals(objectives)

    def profile_diff(self, macro: Dict[str, Any]) -> str:
        """What actually changed in the plan-shaping profile since `macro` was generated,
        as a unified diff — or "" when the drift is elsewhere (thresholds, whose reason
        already carries the numbers) or the plan predates the snapshot (§10)."""
        if macro.get('config_hash') == plan_inputs.plan_config_hash():
            return ""
        old_profile = _snapshot_profile(macro.get('profile_snapshot'))
        return profile_diff_text(old_profile) if old_profile is not None else ""

    def staleness_diff(self, macro: Dict[str, Any]) -> str:
        """Every edit the staleness reason names, as diffs: the profile fields, the goals, the
        plan-shaping constraints (DESIGN_plan_change_continuity.md §6.5) and the science
        documents (DESIGN_plan_staleness.md §11). A snapshot the plan lacks adds nothing."""
        chunks = [self.profile_diff(macro)]

        old_goals = self._goals_still_ahead(macro)
        if old_goals is not None:
            chunks.append(records_diff_text(
                old_goals, plan_inputs.clean_goals(self._db.upcoming_objectives()),
                "goals",
            ))

        old_constraints = _snapshot_records(macro.get('constraints_snapshot'))
        if old_constraints is not None:
            replan = [
                c for c in self._db.get_constraints(_today_str())
                if c.get('replan')
            ]
            chunks.append(records_diff_text(
                old_constraints, plan_inputs.clean_constraints(replan),
                "plan-shaping constraints",
            ))

        old_docs = _snapshot_science(macro.get('science_snapshot'))
        if old_docs is not None:
            chunks.append(science_diff_text(old_docs))
        return "\n\n".join(chunk for chunk in chunks if chunk)

    def _changed_inputs_text(
        self, macro: Optional[Dict[str, Any]]
    ) -> Optional[str]:
        """The staleness reason and its diff for the plan being replaced, or None when
        there is no plan, or it was current (DESIGN_plan_change_continuity.md §6.2)."""
        if not macro:
            return None
        change_reason = self.config_changed(macro)
        if not change_reason:
            return None
        diff = self.staleness_diff(macro)
        return f"{change_reason}\n\n{diff}" if diff else change_reason

    def plan_reshape_verdict(
        self, macro: Dict[str, Any], change_reason: str,
    ) -> Optional[Dict[str, Any]]:
        """The verdict call's read on whether `change_reason` would have reshaped `macro`:
        {"reshaping": bool, "why": str}, or None when no verdict could be had. Fails open
        on purpose — the staleness question must never hang on the network, so any error
        or malformed reply leaves the athlete with the question and no verdict
        (DESIGN_plan_staleness.md §10)."""
        from stamind.openrouter import openrouter_client
        if openrouter_client.show_prompt_only:
            # That flag shows the command's own prompt; this preliminary would print
            # its prompt instead and exit before the one being asked for.
            return None
        try:
            verdict = self.engine._plan_reshape_verdict(
                change_reason, self.staleness_diff(macro), macro.get('strategy') or "",
                self._db.get_mesocycles_for_macrocycle(macro['id']),
            )
        except Exception as e:
            aside(f"Could not get the coach's read on this change: {e}")
            return None
        reshaping = verdict.get('reshaping') if isinstance(verdict, dict) else None
        if not isinstance(reshaping, bool):
            return None
        return {'reshaping': reshaping, 'why': str(verdict.get('why') or "").strip()}

    def plan_fingerprints(
        self, objectives: List[Dict[str, Any]], constraints: List[Dict[str, Any]]
    ) -> PlanFingerprints:
        """The hashes and snapshots of the inputs a strategy is generated against: the one builder,
        for `plan generate`'s proposal and the `plan keep` stamp. Only the `replan = 1`
        constraints are hashed; the full list is a display-only snapshot (DESIGN_constraints.md
        §7)."""
        replan = [c for c in constraints if c.get('replan')]
        return PlanFingerprints(
            goals_hash=plan_inputs.goals_hash(objectives),
            constraints_hash=plan_inputs.constraints_hash(replan),
            config_hash=plan_inputs.plan_config_hash(),
            config_snapshot=self._get_config_snapshot(),
            profile_snapshot=self._get_profile_snapshot(),
            goals_snapshot=json.dumps(plan_inputs.clean_goals(objectives)),
            constraints_snapshot=json.dumps(plan_inputs.clean_constraints(replan)),
            all_constraints_snapshot=json.dumps(
                plan_inputs.clean_constraints_all(constraints)
            ),
            science_snapshot=self._get_science_snapshot(),
        )

    def stamp(self, macro: dict) -> None:
        """Records the current inputs against `macro` on every axis `config_changed` reads, so the
        change stops being flagged (DESIGN_plan_change_continuity.md §6.5). It leaves
        `all_constraints_snapshot`: keeping a plan does not rewrite the strategy that list says
        the coach was shown."""
        constraints = self._db.get_constraints(_today_str())
        prints = self.plan_fingerprints(self._db.upcoming_objectives(), constraints)
        self._db.update_macrocycle_config_hash(
            macro['id'],
            prints.config_hash,
            prints.config_snapshot,
            prints.profile_snapshot,
            goals_hash=prints.goals_hash,
            goals_snapshot=prints.goals_snapshot,
            constraints_hash=prints.constraints_hash,
            constraints_snapshot=prints.constraints_snapshot,
            science_snapshot=prints.science_snapshot,
        )

    def _verdict_key(self, macro: dict, change_reason: str) -> str:
        """What a cached verdict was asked about: the edit itself, not the plan. Two runs
        over one unchanged edit ask once (DESIGN_plan_change_continuity.md §7)."""
        diff = self.staleness_diff(macro)
        return hashlib.sha256(f"{change_reason}\n{diff}".encode()).hexdigest()[:16]

    def cached_verdict(self, macro: dict, change_reason: str) -> Optional[Dict[str, Any]]:
        """The verdict call's read on this edit, asked once and cached against it (§7).

        Fails open exactly as the uncached call does: a network error leaves the caller with
        the question and no verdict, and nothing is cached, so the next run asks again."""
        key = self._verdict_key(macro, change_reason)
        if macro.get('reshape_verdict_key') == key:
            try:
                cached = json.loads(macro.get('reshape_verdict') or "")
            except (ValueError, TypeError):
                cached = None
            if isinstance(cached, dict) and isinstance(cached.get('reshaping'), bool):
                return cached
        verdict = self.plan_reshape_verdict(macro, change_reason)
        # Anything but the shape the caller renders is "no verdict": nothing is cached, so
        # the next run asks again rather than serving a malformed reply forever.
        if not isinstance(verdict, dict) or not isinstance(verdict.get('reshaping'), bool):
            return None
        self._db.save_reshape_verdict(macro['id'], key, json.dumps(verdict))
        return verdict
