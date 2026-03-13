from datetime import datetime
from pracapp.models import AppUser
import logging

logger = logging.getLogger(__name__)


class CustomAuthMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        token = request.COOKIES.get('session_token')
        request.current_user = None

        if token:
            print(f"🔑 Токен в cookie: {token[:20]}...")
            user = AppUser.objects.filter(
                session_token=token,
                token_expires__gt=datetime.now(),
                is_active=True
            ).first()

            if user:
                print(f"✅ Пользователь авторизован: {user.username}")
                request.current_user = user
            else:
                print(f"❌ Токен недействителен или истёк")
        else:
            print(f"🚫 Токен не найден в cookie")

        return self.get_response(request)