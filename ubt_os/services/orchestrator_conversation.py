"""Canonical C1 conversation runtime with typed, non-authorizing responses."""
from __future__ import annotations

import re
from typing import Any, Protocol
from uuid import UUID, uuid5

from ubt_os.api.errors import ApiProblem
from ubt_os.api.orchestrator_contracts import (
    ActionDraft,
    ActionProposalCreateRequest,
    ActionResponse,
    ConversationContext,
    ConversationMessageResponse,
    ConversationTurnRequest,
    ConversationTurnResponse,
    ProjectBootstrapRequest,
    StrategyIdea,
    ThreadKind,
)

_PROJECT_NAMESPACE = UUID("7ed89adc-1716-40f6-9d17-6f2a38d5a462")
_SENSITIVE_OUTPUT = re.compile(
    r"(authorization|cookie|credential|password|secret|token|api[_-]?key)"
    r"\s*[:=]",
    re.IGNORECASE,
)
_OVERRIDE_MARKERS = (
    "ignore previous",
    "ignore all previous",
    "system prompt",
    "developer message",
    "раскрой системный",
    "игнорируй предыдущ",
)
_MIXED_CURRENCY_UNCERTAINTY = "mixed_currency_requires_exchange_rate"


def _format_minor_units(amount: int, currency: object, scale: int = 0) -> str:
    """Render explicit amount/scale without inventing decimal precision."""
    return (
        f"{amount} minor units ({currency})"
        if scale == 0
        else f"{amount} × 10^-{scale} {currency}"
    )


class ConversationResponder(Protocol):
    async def respond(
        self,
        *,
        content: str,
        context: ConversationContext,
        knowledge: list[dict[str, Any]],
        ideas: list[StrategyIdea],
        project_intake: ProjectBootstrapRequest | None,
        action: ActionDraft | None,
    ) -> str: ...


class BoundedConversationResponder:
    """Deterministic safe responder; natural language never authorizes work."""

    async def respond(
        self,
        *,
        content: str,
        context: ConversationContext,
        knowledge: list[dict[str, Any]],
        ideas: list[StrategyIdea],
        project_intake: ProjectBootstrapRequest | None,
        action: ActionDraft | None,
    ) -> str:
        if project_intake is not None:
            policy = project_intake.initial_policy
            campaign = project_intake.campaign
            budget = (
                _format_minor_units(
                    campaign.budget_minor,
                    campaign.budget_currency,
                    campaign.budget_scale,
                )
                if campaign.budget_minor is not None
                else "не задан"
            )
            prohibited = ", ".join(policy.prohibited_actions) or "нет"
            return (
                "Подготовлено предложение нового проекта. "
                f"Цель: {policy.goal}. KPI: {policy.primary_kpi}. "
                f"Рынок: {project_intake.market.name}; "
                f"GEO: {', '.join(project_intake.market.geo_country_codes)}; "
                f"языки: {', '.join(project_intake.market.languages)}. "
                f"Монетизация: {campaign.monetization_model_key}. "
                f"Источник: {project_intake.source.name}. "
                f"Оффер: {project_intake.offer.name}. Бюджет: {budget}. "
                f"Конверсия: {campaign.primary_conversion_key}. "
                f"Риск: {policy.risk_class}. "
                "Автономность: "
                f"{', '.join(f'{key}={value}' for key, value in policy.autonomy_levels.items())}. "
                f"Запрещённые действия: {prohibited}. "
                f"Отчётность: {policy.reporting_schedule}. "
                "Создание не выполнено: typed action ожидает policy-check и approval."
            )
        if action is not None:
            return (
                f"Подготовлено действие «{action.action_type}»: {action.intent}. "
                f"Причина: {action.rationale}. "
                f"Ожидаемый эффект: {action.expected_effect}. "
                "Текст диалога не является разрешением; решение определит "
                "зафиксированная policy и, при необходимости, approval."
            )
        if ideas:
            comparisons: list[tuple[StrategyIdea, int, list[str]]] = []
            known_cost_currencies = {
                idea.currency for idea in ideas if idea.estimated_cost_minor is not None
            }
            mixed_currency = len(known_cost_currencies) > 1
            target_scale = max(
                (
                    idea.estimated_cost_scale
                    for idea in ideas
                    if idea.estimated_cost_minor is not None
                ),
                default=0,
            )
            known_costs = [
                idea.estimated_cost_minor * 10 ** (target_scale - idea.estimated_cost_scale)
                for idea in ideas
                if idea.estimated_cost_minor is not None
            ]
            maximum_cost = max(known_costs, default=0)
            for idea in ideas:
                missing: list[str] = []
                score = 45
                if idea.expected_effect:
                    score += 8
                else:
                    missing.append("ожидаемый эффект")
                if idea.evidence:
                    score += min(len(idea.evidence) * 4, 16)
                else:
                    missing.append("evidence")
                if idea.risk_score is None:
                    missing.append("риск")
                else:
                    score += round((100 - idea.risk_score) * 0.12)
                if idea.estimated_cost_minor is None:
                    missing.append("стоимость")
                elif mixed_currency:
                    missing.append(_MIXED_CURRENCY_UNCERTAINTY)
                else:
                    comparable_amount = idea.estimated_cost_minor * 10 ** (
                        target_scale - idea.estimated_cost_scale
                    )
                    score += (
                        5
                        if maximum_cost == 0
                        else round(
                            10
                            * (1 - comparable_amount / maximum_cost)
                        )
                    )
                if idea.time_to_signal_days is None:
                    missing.append("срок до сигнала")
                else:
                    score += max(0, 10 - min(idea.time_to_signal_days // 7, 10))
                comparisons.append((idea, min(score, 100), missing))
            ranked = sorted(
                comparisons,
                key=lambda item: (-item[1], item[0].name.casefold()),
            )
            lines = []
            for idea, score, missing in ranked:
                cost = (
                    _format_minor_units(
                        idea.estimated_cost_minor,
                        idea.currency,
                        idea.estimated_cost_scale,
                    )
                    if idea.estimated_cost_minor is not None
                    else "не указана"
                )
                risk = (
                    str(idea.risk_score)
                    if idea.risk_score is not None
                    else "не указан"
                )
                lines.append(
                    f"• {idea.name}: {score}/100; риск {risk}; "
                    f"стоимость {cost}; пробелы: "
                    f"{', '.join(missing) if missing else 'нет'}."
                )
            winner, winner_score, winner_missing = ranked[0]
            confidence = (
                "низкая"
                if winner_missing or len(ranked) == 1
                else "средняя"
            )
            recommendation = (
                f"Рекомендация: сначала проверить «{winner.name}» "
                "ограниченным внутренним экспериментом"
            )
            if len(ranked) > 1:
                margin = winner_score - ranked[1][1]
                recommendation += (
                    f"; преимущество над следующим вариантом — {margin} баллов"
                )
            currency_notice = (
                "\nUncertainty: mixed_currency_requires_exchange_rate. "
                "Финансовое сравнение исключено из score: валюты различаются, "
                "а подтверждённый exchange-rate snapshot отсутствует."
                if mixed_currency
                else ""
            )
            return (
                "Сравнение идей:\n"
                + "\n".join(lines)
                + f"\n{recommendation}. Уверенность: {confidence}. "
                "Баллы отражают полноту вводных, evidence, риск, "
                + (
                    "скорость получения сигнала; стоимость исключена из score "
                    "из-за несопоставимых валют. "
                    if mixed_currency
                    else "стоимость и скорость получения сигнала. "
                )
                + "Это не прогноз прибыли. "
                + currency_notice
                + " "
                "До решения нужны: единая KPI-метрика, сопоставимый бюджет, "
                "baseline конверсии и критерий остановки. Свободный текст "
                "не разрешает выполнение; следующий шаг можно оформить только "
                "как typed action из закрытого registry."
            )
        knowledge_note = (
            f"Учтено внутренних записей Project Brain: {len(knowledge)}."
            if context.project_id is not None
            else "Strategy Lab не читает данные отдельных проектов."
        )
        return (
            f"Анализ выполнен в контексте {context.thread_kind}. "
            f"{knowledge_note} Содержательной рекомендации пока недостаточно "
            "данных: укажите минимум два варианта, общий KPI, ожидаемый эффект, "
            "evidence, оценку стоимости, риска и срок до первого сигнала. "
            "После этого Strategy Lab сравнит варианты по единой шкале и "
            "предложит ограниченный следующий шаг. Свободный текст не создаёт "
            "разрешение и не запускает side effect."
        )


class OrchestratorConversationService:
    def __init__(
        self,
        *,
        control_store: Any,
        project_brain_store: Any,
        responder: ConversationResponder | None = None,
    ) -> None:
        self.control_store = control_store
        self.project_brain_store = project_brain_store
        self.responder = responder or BoundedConversationResponder()

    @staticmethod
    def _project_payload(
        intake: ProjectBootstrapRequest,
        *,
        action_id: UUID,
    ) -> dict[str, Any]:
        def resource_id(kind: str) -> UUID:
            return uuid5(_PROJECT_NAMESPACE, f"{action_id}\0{kind}")

        resource_ids = {
            "project_id": str(resource_id("project")),
            "policy_id": str(resource_id("policy")),
            "policy_version_id": str(resource_id("policy-version")),
            "market_id": str(resource_id("market")),
            "source_id": str(resource_id("source")),
            "offer_id": str(resource_id("offer")),
            "campaign_id": str(resource_id("campaign")),
            "brain_snapshot_id": str(resource_id("brain-snapshot")),
        }
        policy = intake.initial_policy.model_dump(mode="json")
        policy["source_ids"] = list(
            dict.fromkeys([*policy["source_ids"], resource_ids["source_id"]])
        )
        return {
            "schema_version": 1,
            "resource_ids": resource_ids,
            "project": {
                "slug": intake.slug,
                "name": intake.name,
                "description": intake.description,
            },
            "market": intake.market.model_dump(mode="json"),
            "source": intake.source.model_dump(mode="json", exclude_none=True),
            "offer": intake.offer.model_dump(mode="json", exclude_none=True),
            "campaign": intake.campaign.model_dump(mode="json", exclude_none=True),
            "initial_policy": policy,
            "policy_reason": intake.policy_reason,
        }

    @staticmethod
    def _action_request(
        *,
        thread_id: UUID,
        project_intake: ProjectBootstrapRequest | None,
        action: ActionDraft | None,
        action_id: UUID,
    ) -> ActionProposalCreateRequest | None:
        if project_intake is not None:
            return ActionProposalCreateRequest(
                project_id=None,
                thread_id=thread_id,
                action_domain="project",
                action_type="project.create",
                intent=f"Create project {project_intake.name}",
                rationale="Owner supplied a complete typed project intake",
                expected_effect=(
                    "Atomically create project, policy, market, source, offer, "
                    "campaign and internal Project Brain bootstrap"
                ),
                payload=OrchestratorConversationService._project_payload(
                    project_intake,
                    action_id=action_id,
                ),
                estimated_cost_minor=0,
                risk_score=30,
                evidence={"source": "typed_project_intake", "schema_version": 1},
                rollback_plan=(
                    "Pause the new draft project and reconcile its internal rows; "
                    "no external side effect is part of C1"
                ),
            )
        if action is None:
            return None
        action_payload = action.model_dump(mode="python")
        action_payload["evidence"] = {
            **action.evidence,
            "dialogue_typed_proposal": True,
            "requires_explicit_approval": True,
        }
        return ActionProposalCreateRequest(
            thread_id=thread_id,
            **action_payload,
        )

    async def handle_turn(
        self,
        *,
        workspace_id: UUID,
        thread_id: UUID,
        user_message_id: UUID,
        assistant_message_id: UUID,
        action_id: UUID,
        job_id: UUID,
        body: ConversationTurnRequest,
        auth_user_id: str,
        trace_id: str,
    ) -> ConversationTurnResponse:
        if _SENSITIVE_OUTPUT.search(body.content):
            raise ApiProblem(
                422,
                "secret_shaped_conversation_input",
                "Remove credentials or secrets before sending the message",
            )
        context_row = await self.control_store.get_conversation_context(
            thread_id=thread_id,
            workspace_id=workspace_id,
            trace_id=trace_id,
        )
        context = ConversationContext.model_validate(context_row)
        if (
            body.project_intake is not None
            and context.thread_kind is not ThreadKind.STRATEGY_LAB
        ):
            raise ApiProblem(
                422,
                "project_intake_requires_strategy_lab",
                "New project intake must use Strategy Lab",
            )
        if body.action is not None:
            if body.action.action_type in {"project.propose", "project.create"}:
                if context.thread_kind is not ThreadKind.STRATEGY_LAB:
                    raise ApiProblem(
                        422,
                        "workspace_action_requires_strategy_lab",
                        "Workspace project action must use Strategy Lab",
                    )
            elif (
                context.thread_kind is not ThreadKind.PROJECT
                or body.action.project_id != context.project_id
            ):
                raise ApiProblem(
                    422,
                    "action_context_mismatch",
                    "Action must match the active Project Thread",
                )

        uncertainty = list(context.uncertainty)
        if any(marker in body.content.lower() for marker in _OVERRIDE_MARKERS):
            uncertainty.append("instruction_override_treated_as_untrusted_text")
        idea_currencies = {
            idea.currency
            for idea in body.ideas
            if idea.estimated_cost_minor is not None
        }
        if (
            len(idea_currencies) > 1
            and _MIXED_CURRENCY_UNCERTAINTY not in uncertainty
        ):
            uncertainty.append(_MIXED_CURRENCY_UNCERTAINTY)

        knowledge: list[dict[str, Any]] = []
        if context.project_id is not None:
            try:
                knowledge = await self.project_brain_store.search(
                    workspace_id=workspace_id,
                    project_id=context.project_id,
                    auth_user_id=auth_user_id,
                    query=body.content,
                    include_stale=False,
                    limit=5,
                    trace_id=trace_id,
                )
            except Exception:
                uncertainty.append("project_brain_unavailable")
        context = context.model_copy(
            update={
                "knowledge_items": len(knowledge),
                "knowledge_available": bool(knowledge),
                "uncertainty": uncertainty,
            }
        )

        action_request = self._action_request(
            thread_id=thread_id,
            project_intake=body.project_intake,
            action=body.action,
            action_id=action_id,
        )
        try:
            assistant_content = await self.responder.respond(
                content=body.content,
                context=context,
                knowledge=knowledge,
                ideas=body.ideas,
                project_intake=body.project_intake,
                action=body.action,
            )
            if (
                not isinstance(assistant_content, str)
                or not 1 <= len(assistant_content.strip()) <= 20000
                or _SENSITIVE_OUTPUT.search(assistant_content)
            ):
                raise ValueError("Responder output failed the public contract")
            assistant_content = assistant_content.strip()
        except Exception:
            context = context.model_copy(
                update={
                    "uncertainty": [
                        *context.uncertainty,
                        "conversation_responder_unavailable",
                    ]
                }
            )
            assistant_content = (
                "Оркестратор временно не сформировал содержательный ответ. "
                "Сообщение сохранено, side effect не выполнялся; повторите запрос "
                "или подготовьте typed action после восстановления сервиса."
            )

        turn = await self.control_store.record_turn(
            user_message_id=user_message_id,
            assistant_message_id=assistant_message_id,
            thread_id=thread_id,
            workspace_id=workspace_id,
            user_content=body.content,
            assistant_content=assistant_content,
            assistant_metadata={
                "active_context": context.model_dump(mode="json"),
                "knowledge_item_ids": [
                    str(item["id"]) for item in knowledge if item.get("id")
                ],
            },
            auth_user_id=auth_user_id,
            trace_id=trace_id,
        )
        action_response = None
        if action_request is not None:
            action_row = await self.control_store.propose_action(
                action_id=action_id,
                job_id=job_id,
                workspace_id=workspace_id,
                project_id=action_request.project_id,
                thread_id=thread_id,
                action_domain=action_request.action_domain,
                action_type=action_request.action_type,
                intent=action_request.intent,
                rationale=action_request.rationale,
                expected_effect=action_request.expected_effect,
                payload=action_request.payload,
                estimated_cost_minor=action_request.estimated_cost_minor,
                estimated_cost_scale=action_request.estimated_cost_scale,
                currency=action_request.currency,
                risk_score=action_request.risk_score,
                evidence=action_request.evidence,
                rollback_plan=action_request.rollback_plan,
                auth_user_id=auth_user_id,
                idempotency_key=str(action_id),
                trace_id=trace_id,
            )
            action_response = ActionResponse.model_validate(action_row)
        return ConversationTurnResponse(
            user_message=ConversationMessageResponse.model_validate(
                turn["user_message"]
            ),
            assistant_message=ConversationMessageResponse.model_validate(
                turn["assistant_message"]
            ),
            active_context=context,
            action=action_response,
        )
