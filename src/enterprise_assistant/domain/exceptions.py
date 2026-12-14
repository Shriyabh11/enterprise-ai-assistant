"""Error hierarchy. Every error the system raises on purpose derives from AssistantError.

    AssistantError
    ├── SecurityError
    │   ├── AuthenticationError        (401)  no/invalid credentials
    │   ├── AuthorizationError         (403)  authenticated but not allowed
    │   ├── TenantBoundaryViolation    (403)  data or request crossed tenants
    │   └── InvalidTokenError          (403)  bad / expired signed context or approval token
    ├── NotFoundError                  (404)  also used when a resource exists in another tenant
    ├── ValidationFailure              (422)
    ├── ApprovalError
    │   ├── ApprovalStateError         (409)  illegal state transition
    │   └── ApprovalExpiredError       (410)
    ├── GuardrailBlocked               (400)
    ├── HarnessError                   run-level failures raised by the harness
    │   ├── BudgetExceeded
    │   │   ├── ModelCallLimitExceeded
    │   │   ├── ToolCallLimitExceeded
    │   │   └── ExecutionBudgetExceeded  (tokens / wall clock)
    │   ├── ModelError                 model invocation failed
    │   │   ├── TransientModelError    retryable
    │   │   └── ModelConfigurationError
    │   └── ToolError                  tool invocation failed
    │       ├── TransientToolError     retryable
    │       └── ToolUnavailableError   MCP server down / tool not discovered
    └── RateLimited                    (429)
"""

from __future__ import annotations


class AssistantError(Exception):
    code = "assistant_error"
    http_status = 500

    def __init__(self, message: str = "") -> None:
        super().__init__(message or self.__class__.__name__)
        self.message = message or self.__class__.__name__


class SecurityError(AssistantError):
    code = "security_error"
    http_status = 403


class AuthenticationError(SecurityError):
    code = "unauthenticated"
    http_status = 401


class AuthorizationError(SecurityError):
    code = "forbidden"


class TenantBoundaryViolation(SecurityError):
    code = "tenant_boundary_violation"


class InvalidTokenError(SecurityError):
    code = "invalid_token"


class NotFoundError(AssistantError):
    code = "not_found"
    http_status = 404


class ValidationFailure(AssistantError):
    code = "validation_error"
    http_status = 422


class RateLimited(AssistantError):
    code = "rate_limited"
    http_status = 429


class GuardrailBlocked(AssistantError):
    code = "guardrail_blocked"
    http_status = 400


class ApprovalError(AssistantError):
    code = "approval_error"
    http_status = 400


class ApprovalStateError(ApprovalError):
    code = "approval_state_conflict"
    http_status = 409


class ApprovalExpiredError(ApprovalError):
    code = "approval_expired"
    http_status = 410


class HarnessError(AssistantError):
    code = "harness_error"


class BudgetExceeded(HarnessError):
    code = "budget_exceeded"


class ModelCallLimitExceeded(BudgetExceeded):
    code = "model_call_limit"


class ToolCallLimitExceeded(BudgetExceeded):
    code = "tool_call_limit"


class ExecutionBudgetExceeded(BudgetExceeded):
    code = "execution_budget"


class ModelError(HarnessError):
    code = "model_error"


class TransientModelError(ModelError):
    code = "model_transient_error"


class ModelConfigurationError(ModelError):
    code = "model_configuration_error"


class ToolError(HarnessError):
    code = "tool_error"


class TransientToolError(ToolError):
    code = "tool_transient_error"


class ToolUnavailableError(ToolError):
    code = "tool_unavailable"
