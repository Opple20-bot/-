"""사용자에게 그대로 보여줄 수 있는 오류. 메시지에는 '무엇이 문제이고 어떻게 고치는지'를 담는다."""


class UrbanAutoError(Exception):
    """업무 오류의 최상위. CLI·화면은 이 예외만 잡아 메시지를 보여준다."""


class InputError(UrbanAutoError):
    """입력 파일·값이 잘못됨. 사용자가 고칠 수 있다."""


class ConfigError(UrbanAutoError):
    """인증키 등 설정 누락."""


class ProviderError(UrbanAutoError):
    """외부 API 실패 또는 예상과 다른 응답."""
