"""
Workflow Engine Service
Handles workflow rule evaluation and execution
"""

import logging
import time
from datetime import datetime
from typing import Any, Dict, List, Optional

from app import db
from app.models import Project, Task, TimeEntry, User
from app.models.workflow import WorkflowExecution, WorkflowRule
from app.utils.db import safe_commit

logger = logging.getLogger(__name__)


class WorkflowEngine:
    """Engine for evaluating and executing workflow rules"""

    @staticmethod
    def evaluate_trigger(rule: WorkflowRule, event: Dict[str, Any]) -> bool:
        """Check if a rule should be triggered by an event"""
        if not rule.enabled:
            return False

        if rule.trigger_type != event.get("type"):
            return False

        # Evaluate additional conditions if present
        if rule.trigger_conditions:
            if not WorkflowEngine._evaluate_conditions(rule.trigger_conditions, event.get("data", {})):
                return False

        return True

    @staticmethod
    def _evaluate_conditions(conditions: List[Dict], event_data: Dict) -> bool:
        """Evaluate trigger conditions against event data"""
        for condition in conditions:
            field = condition.get("field")
            operator = condition.get("operator")
            value = condition.get("value")

            if field not in event_data:
                return False

            event_value = event_data[field]

            if not WorkflowEngine._compare_values(event_value, operator or "", value):
                return False

        return True

    @staticmethod
    def _compare_values(actual: Any, operator: str, expected: Any) -> bool:
        """Compare values based on operator"""
        if operator == "==":
            return actual == expected
        elif operator == "!=":
            return actual != expected
        elif operator == ">":
            return actual > expected
        elif operator == ">=":
            return actual >= expected
        elif operator == "<":
            return actual < expected
        elif operator == "<=":
            return actual <= expected
        elif operator == "in":
            return actual in expected if isinstance(expected, list) else False
        elif operator == "not_in":
            return actual not in expected if isinstance(expected, list) else True
        elif operator == "contains":
            return expected in str(actual) if actual else False
        else:
            logger.warning(f"Unknown operator: {operator}")
            return False

    @staticmethod
    def execute_rule(rule: WorkflowRule, event: Dict[str, Any]) -> Dict[str, Any]:
        """Execute a workflow rule"""
        start_time = time.time()

        try:
            # Evaluate trigger
            if not WorkflowEngine.evaluate_trigger(rule, event):
                return {
                    "success": False,
                    "message": "Trigger conditions not met",
                    "executed": False,
                }

            # Execute actions
            results = []
            context = event.get("data", {})

            for action in rule.actions:
                try:
                    result = WorkflowEngine._perform_action(action, context, rule)
                    results.append({"action": action, "success": True, "result": result})
                except Exception:
                    logger.exception("Error executing action %s", action)
                    results.append({"action": action, "success": False, "error": "Action execution failed"})

            # Log execution
            execution_time_ms = int((time.time() - start_time) * 1000)
            success = all(r.get("success", False) for r in results)

            execution = WorkflowExecution(
                rule_id=rule.id,
                executed_at=datetime.utcnow(),
                success=success,
                error_message=None if success else "Some actions failed",
                result=results,
                trigger_event=event,
                execution_time_ms=execution_time_ms,
            )
            db.session.add(execution)

            # Update rule stats
            rule.last_executed_at = datetime.utcnow()
            rule.execution_count += 1

            # Use safe_commit for proper error handling
            if not safe_commit("execute_workflow_rule", {"rule_id": rule.id, "execution_count": rule.execution_count}):
                logger.error(f"Failed to commit workflow execution for rule {rule.id}")
                db.session.rollback()
                return {
                    "success": False,
                    "message": "Database error during workflow execution",
                    "results": results,
                    "execution_time_ms": execution_time_ms,
                }

            return {
                "success": success,
                "message": "Workflow executed successfully" if success else "Some actions failed",
                "results": results,
                "execution_time_ms": execution_time_ms,
            }

        except Exception:
            logger.exception("Error executing workflow rule %s", rule.id)

            execution_time_ms = int((time.time() - start_time) * 1000)
            execution = WorkflowExecution(
                rule_id=rule.id,
                executed_at=datetime.utcnow(),
                success=False,
                error_message="Workflow execution failed",
                result=None,
                trigger_event=event,
                execution_time_ms=execution_time_ms,
            )
            db.session.add(execution)
            # Use safe_commit for proper error handling
            if not safe_commit("execute_workflow_rule_error", {"rule_id": rule.id}):
                logger.error(f"Failed to commit workflow execution error for rule {rule.id}")
                db.session.rollback()

            return {
                "success": False,
                "message": "Workflow execution failed",
                "error": "Workflow execution failed",
            }

    PROJECT_UPDATE_ALLOWLIST = frozenset(
        {
            "name",
            "description",
            "status",
            "billable",
            "hourly_rate",
            "billing_ref",
            "code",
            "estimated_hours",
            "budget_amount",
            "budget_threshold_percent",
            "custom_fields",
            "color",
        }
    )

    @staticmethod
    def _rule_owner(rule: WorkflowRule) -> User:
        owner = User.query.get(rule.user_id)
        if not owner:
            raise ValueError("Workflow owner not found")
        return owner

    @staticmethod
    def _require_owner_can_edit_project(owner: User, project: Project) -> None:
        from app.utils.permissions import user_can_edit_project
        from app.utils.scope_filter import user_can_access_project

        if not project or not user_can_access_project(owner, project.id) or not user_can_edit_project(owner, project):
            raise ValueError("Workflow owner cannot edit this project")

    @staticmethod
    def _require_owner_can_edit_task(owner: User, task: Task) -> None:
        project = task.project if task and task.project_id else None
        if project is None and task and task.project_id:
            project = Project.query.get(task.project_id)
        WorkflowEngine._require_owner_can_edit_project(owner, project)

    @staticmethod
    def _require_owner_can_use_context(owner: User, context: Dict[str, Any]) -> None:
        from app.utils.scope_filter import user_can_access_project

        project_id = context.get("project_id")
        if project_id and not user_can_access_project(owner, int(project_id)):
            raise ValueError("Workflow owner cannot access this project")

    @staticmethod
    def _perform_action(action: Dict[str, Any], context: Dict[str, Any], rule: WorkflowRule) -> Any:
        """Perform a single action as the rule owner."""
        action_type = action.get("type")

        if action_type == "log_time":
            return WorkflowEngine._action_log_time(action, context, rule)
        elif action_type == "send_notification":
            return WorkflowEngine._action_send_notification(action, context, rule)
        elif action_type == "update_status":
            return WorkflowEngine._action_update_status(action, context, rule)
        elif action_type == "assign_task":
            return WorkflowEngine._action_assign_task(action, context, rule)
        elif action_type == "create_task":
            return WorkflowEngine._action_create_task(action, context, rule)
        elif action_type == "update_project":
            return WorkflowEngine._action_update_project(action, context, rule)
        elif action_type == "send_email":
            return WorkflowEngine._action_send_email(action, context, rule)
        elif action_type == "webhook":
            return WorkflowEngine._action_webhook(action, context, rule)
        else:
            raise ValueError(f"Unknown action type: {action_type}")

    @staticmethod
    def _action_log_time(action: Dict, context: Dict, rule: WorkflowRule) -> Dict:
        """Auto-log time entry"""
        from app.services.time_tracking_service import TimeTrackingService

        service = TimeTrackingService()

        # Resolve template variables
        project_id = WorkflowEngine._resolve_template(action.get("project_id"), context)
        task_id = WorkflowEngine._resolve_template(action.get("task_id"), context)
        duration = WorkflowEngine._resolve_template(action.get("duration"), context)
        notes = WorkflowEngine._resolve_template(action.get("notes", ""), context)

        if not project_id:
            raise ValueError("project_id is required for log_time action")

        owner = WorkflowEngine._rule_owner(rule)
        project = Project.query.get(int(project_id))
        from app.utils.scope_filter import user_can_access_project

        if not project or not user_can_access_project(owner, project.id):
            raise ValueError("Workflow owner cannot log time on this project")

        # Calculate start/end time from duration
        from datetime import timedelta

        end_time = datetime.utcnow()
        start_time = end_time - timedelta(hours=float(duration) if duration else 0)

        # Only an administrator's rule may book time for somebody else (the user of the event).
        target_user_id = rule.user_id
        if owner.is_admin and context.get("user_id"):
            target_user_id = int(context["user_id"])

        result = service.create_manual_entry(
            user_id=target_user_id,
            project_id=int(project_id),
            start_time=start_time,
            end_time=end_time,
            task_id=int(task_id) if task_id else None,
            notes=notes,
            billable=action.get("billable", True),
        )

        return result

    @staticmethod
    def _action_send_notification(action: Dict, context: Dict, rule: WorkflowRule) -> Dict:
        """Send notification"""
        from app.utils.notification_service import NotificationService

        owner = WorkflowEngine._rule_owner(rule)
        WorkflowEngine._require_owner_can_use_context(owner, context)
        service = NotificationService()

        title = WorkflowEngine._resolve_template(action.get("title", ""), context)
        message = WorkflowEngine._resolve_template(action.get("message", ""), context)
        user_id = WorkflowEngine._resolve_template(action.get("user_id"), context) or owner.id

        if not user_id:
            raise ValueError("user_id is required for send_notification action")
        if int(user_id) != owner.id and not owner.is_admin:
            raise ValueError("Workflow owner cannot notify this user")

        service.send_notification(
            user_id=int(user_id),
            title=title,
            message=message,
            type=action.get("notification_type", "info"),
            priority=action.get("priority", "normal"),
        )

        return {"sent": True, "user_id": user_id}

    @staticmethod
    def _action_update_status(action: Dict, context: Dict, rule: WorkflowRule) -> Dict:
        """Update task/project status"""
        owner = WorkflowEngine._rule_owner(rule)
        entity_type = action.get("entity_type")  # 'task' or 'project'
        entity_id = WorkflowEngine._resolve_template(action.get("entity_id"), context)
        status = action.get("status")

        if entity_type == "task":
            task = Task.query.get(entity_id)
            if task:
                WorkflowEngine._require_owner_can_edit_task(owner, task)
                task.status = status
                if not safe_commit("workflow_update_task_status", {"task_id": entity_id, "status": status}):
                    db.session.rollback()
                    raise ValueError(f"Failed to update task {entity_id} status")
                return {"updated": True, "entity": "task", "id": entity_id}
        elif entity_type == "project":
            project = Project.query.get(entity_id)
            if project:
                WorkflowEngine._require_owner_can_edit_project(owner, project)
                project.status = status
                if not safe_commit("workflow_update_project_status", {"project_id": entity_id, "status": status}):
                    db.session.rollback()
                    raise ValueError(f"Failed to update project {entity_id} status")
                return {"updated": True, "entity": "project", "id": entity_id}

        raise ValueError(f"Entity not found: {entity_type} {entity_id}")

    @staticmethod
    def _action_assign_task(action: Dict, context: Dict, rule: WorkflowRule) -> Dict:
        """Assign task to user"""
        owner = WorkflowEngine._rule_owner(rule)
        task_id = WorkflowEngine._resolve_template(action.get("task_id"), context)
        user_id = WorkflowEngine._resolve_template(action.get("user_id"), context)

        task = Task.query.get(task_id)
        if not task:
            raise ValueError(f"Task not found: {task_id}")
        WorkflowEngine._require_owner_can_edit_task(owner, task)

        task.set_assignees([int(user_id)])
        if not safe_commit("workflow_assign_task", {"task_id": task_id, "user_id": user_id}):
            db.session.rollback()
            raise ValueError(f"Failed to assign task {task_id} to user {user_id}")

        return {"assigned": True, "task_id": task_id, "user_id": user_id}

    @staticmethod
    def _action_create_task(action: Dict, context: Dict, rule: WorkflowRule) -> Dict:
        """Create a new task"""
        owner = WorkflowEngine._rule_owner(rule)
        project_id = WorkflowEngine._resolve_template(action.get("project_id"), context)
        name = WorkflowEngine._resolve_template(action.get("name"), context)
        description = WorkflowEngine._resolve_template(action.get("description", ""), context)

        if not project_id or not name:
            raise ValueError("project_id and name are required for create_task action")
        project = Project.query.get(int(project_id))
        WorkflowEngine._require_owner_can_edit_project(owner, project)

        task = Task(
            project_id=int(project_id),
            name=name,
            description=description,
            status=action.get("status", "todo"),
            priority=action.get("priority", "medium"),
        )
        db.session.add(task)
        if not safe_commit("workflow_create_task", {"project_id": project_id, "name": name}):
            db.session.rollback()
            raise ValueError(f"Failed to create task in project {project_id}")

        return {"created": True, "task_id": task.id}

    @staticmethod
    def _action_update_project(action: Dict, context: Dict, rule: WorkflowRule) -> Dict:
        """Update project"""
        owner = WorkflowEngine._rule_owner(rule)
        project_id = WorkflowEngine._resolve_template(action.get("project_id"), context)
        updates = action.get("updates", {})

        project = Project.query.get(project_id)
        if not project:
            raise ValueError(f"Project not found: {project_id}")
        WorkflowEngine._require_owner_can_edit_project(owner, project)

        for key, value in updates.items():
            if key not in WorkflowEngine.PROJECT_UPDATE_ALLOWLIST:
                continue
            if hasattr(project, key):
                resolved_value = WorkflowEngine._resolve_template(value, context)
                setattr(project, key, resolved_value)

        if not safe_commit("workflow_update_project", {"project_id": project_id, "updates": list(updates.keys())}):
            db.session.rollback()
            raise ValueError(f"Failed to update project {project_id}")

        return {"updated": True, "project_id": project_id}

    @staticmethod
    def _action_send_email(action: Dict, context: Dict, rule: WorkflowRule) -> Dict:
        """Send email"""
        from app.utils.email import send_template_email

        owner = WorkflowEngine._rule_owner(rule)
        WorkflowEngine._require_owner_can_use_context(owner, context)
        to = WorkflowEngine._resolve_template(action.get("to"), context)
        subject = WorkflowEngine._resolve_template(action.get("subject"), context)
        template = str(action.get("template") or "")
        data = action.get("data", {})

        if not template.startswith("email/") or ".." in template:
            raise ValueError("Workflow emails can only use templates from the email folder")
        # The mail goes out under the company's sender address, so an ordinary user's rule
        # may only write to that user.
        if not owner.is_admin and (to or "").strip().lower() != (owner.email or "").strip().lower():
            raise ValueError("Workflow owner can only send email to their own address")

        # Resolve template variables in data
        resolved_data = {k: WorkflowEngine._resolve_template(v, context) for k, v in data.items()}

        send_template_email(to=to, subject=subject, template=template, **resolved_data)

        return {"sent": True, "to": to}

    @staticmethod
    def _action_webhook(action: Dict, context: Dict, rule: WorkflowRule) -> Dict:
        """Trigger webhook"""
        import requests

        from app.utils.outbound_url import UnsafeOutboundURL, validate_outbound_url

        owner = WorkflowEngine._rule_owner(rule)
        WorkflowEngine._require_owner_can_use_context(owner, context)
        if not owner.is_admin:
            raise ValueError("Only admin workflow owners can trigger webhooks")

        url = action.get("url")
        method = action.get("method", "POST")
        payload = action.get("payload", {})

        if not url:
            return {"sent": False, "error": "missing url"}

        # Resolve template variables in URL and payload, then block SSRF targets
        url = WorkflowEngine._resolve_template(url, context)
        try:
            url = validate_outbound_url(url)
        except UnsafeOutboundURL:
            logger.warning("Blocked unsafe outbound webhook URL for workflow action")
            return {"sent": False, "error": "unsafe url"}

        resolved_payload = {k: WorkflowEngine._resolve_template(v, context) for k, v in payload.items()}

        response = requests.request(method=method, url=url, json=resolved_payload, timeout=10, allow_redirects=False)

        return {"sent": True, "status_code": response.status_code}

    @staticmethod
    def _resolve_template(value: Any, context: Dict) -> Any:
        """Resolve template variables like {{task.name}}"""
        if isinstance(value, str):
            import re

            def replace_var(match):
                var_path = match.group(1).strip()
                parts = var_path.split(".")
                result = context
                for part in parts:
                    if isinstance(result, dict):
                        result = result.get(part)
                    elif hasattr(result, part):
                        result = getattr(result, part)
                    else:
                        return match.group(0)  # Return original if not found
                return str(result) if result is not None else ""

            return re.sub(r"\{\{([^}]+)\}\}", replace_var, value)
        return value

    @staticmethod
    def trigger_event(event_type: str, event_data: Dict[str, Any]) -> List[Dict[str, Any]]:
        """Trigger workflow evaluation for an event.

        event_data should include user_id for rule scoping. Optional keys vary by trigger
        (task_id, invoice_id, entry_id, task, invoice, etc.) for template variables.
        """
        query = WorkflowRule.query.filter(
            WorkflowRule.trigger_type == event_type,
            WorkflowRule.enabled == True,  # noqa: E712
        )
        user_id = event_data.get("user_id")
        if user_id is not None:
            query = query.filter(WorkflowRule.user_id == user_id)

        rules = query.order_by(WorkflowRule.priority.desc()).all()

        event = {"type": event_type, "data": event_data}
        results = []

        for rule in rules:
            try:
                result = WorkflowEngine.execute_rule(rule, event)
                results.append({"rule_id": rule.id, "rule_name": rule.name, **result})
            except Exception:
                logger.exception("Error executing rule %s", rule.id)
                results.append(
                    {"rule_id": rule.id, "rule_name": rule.name, "success": False, "error": "Workflow execution failed"}
                )

        return results
