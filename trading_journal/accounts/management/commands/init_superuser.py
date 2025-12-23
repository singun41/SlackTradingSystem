from django.core.management.base import BaseCommand
from django.contrib.auth import get_user_model
import os

User = get_user_model()

class Command(BaseCommand):
	help = '환경 변수를 사용하여 슈퍼유저를 생성합니다.'

	def handle(self, *args, **options):
		username = os.environ.get('DJANGO_SUPERUSER_USERNAME', 'admin')
		password = os.environ.get('DJANGO_SUPERUSER_PASSWORD', 'admin')
		email = os.environ.get('DJANGO_SUPERUSER_EMAIL', '')

		if not username or not password:
			self.stdout.write(self.style.ERROR('Error: DJANGO_SUPERUSER_USERNAME 또는 DJANGO_SUPERUSER_PASSWORD 환경 변수가 설정되지 않았습니다.'))
			return

		if not User.objects.filter(username=username).exists():
			User.objects.create_superuser(
				username=username,
				email=email,
				password=password
			)
			self.stdout.write(self.style.SUCCESS(f'Successfully created superuser: {username}'))
		else:
			self.stdout.write(self.style.WARNING(f'Superuser {username} already exists.'))
