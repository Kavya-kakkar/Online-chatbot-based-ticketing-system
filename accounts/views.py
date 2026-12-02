from django.contrib import auth, messages
from django.contrib.auth.models import User
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError
from django.core.validators import validate_email
from django.shortcuts import redirect, render
from django.utils.http import url_has_allowed_host_and_scheme


def _safe_next_url(request, fallback='index'):
    next_url = request.POST.get('next') or request.GET.get('next') or ''
    if next_url and url_has_allowed_host_and_scheme(
        url=next_url,
        allowed_hosts={request.get_host()},
        require_https=request.is_secure(),
    ):
        return next_url
    return fallback


def login(request):
    if request.user.is_authenticated:
        return redirect(_safe_next_url(request))

    next_url = request.GET.get('next', '')
    if request.method == 'POST':
        identifier = request.POST.get('username', '').strip()
        password = request.POST.get('password', '')
        remember_me = request.POST.get('remember_me') == 'on'
        next_url = request.POST.get('next', '')

        if not identifier or not password:
            messages.error(request, 'Please enter both username and password.')
            return render(request, 'login.html', {'username': identifier, 'next': next_url})

        auth_username = identifier
        if '@' in identifier and not User.objects.filter(username=identifier).exists():
            matched_users = User.objects.filter(email__iexact=identifier)
            if matched_users.count() == 1:
                auth_username = matched_users.first().username

        user = auth.authenticate(request, username=auth_username, password=password)
        if user is not None:
            auth.login(request, user)
            if remember_me:
                request.session.set_expiry(1209600)  # 14 days
            else:
                request.session.set_expiry(0)  # Browser session
            messages.success(request, f'Welcome back, {user.first_name or user.username}!')
            return redirect(_safe_next_url(request))

        messages.error(request, 'Invalid username or password.')
        return render(request, 'login.html', {'username': identifier, 'next': next_url})

    return render(request, 'login.html', {'next': next_url})


def register(request):
    if request.user.is_authenticated:
        return redirect('index')

    if request.method == 'POST':
        first_name = request.POST.get('first_name', '').strip()
        last_name = request.POST.get('last_name', '').strip()
        username = request.POST.get('username', '').strip()
        email = request.POST.get('email', '').strip()
        password = request.POST.get('password', '')
        password2 = request.POST.get('password2', '')

        form_data = {
            'first_name': first_name,
            'last_name': last_name,
            'username': username,
            'email': email,
        }

        if not all([first_name, last_name, username, email, password, password2]):
            messages.error(request, 'All fields are required.')
            return render(request, 'register.html', {'form_data': form_data})

        try:
            validate_email(email)
        except ValidationError:
            messages.error(request, 'Please enter a valid email address.')
            return render(request, 'register.html', {'form_data': form_data})

        if password != password2:
            messages.error(request, 'Passwords do not match.')
            return render(request, 'register.html', {'form_data': form_data})

        if User.objects.filter(username__iexact=username).exists():
            messages.error(request, 'That username is already taken.')
            return render(request, 'register.html', {'form_data': form_data})

        if User.objects.filter(email__iexact=email).exists():
            messages.error(request, 'An account with this email already exists.')
            return render(request, 'register.html', {'form_data': form_data})

        candidate = User(
            username=username,
            email=email,
            first_name=first_name,
            last_name=last_name,
        )
        try:
            validate_password(password, user=candidate)
        except ValidationError as exc:
            for err in exc.messages:
                messages.error(request, err)
            return render(request, 'register.html', {'form_data': form_data})

        User.objects.create_user(
            username=username,
            password=password,
            email=email,
            first_name=first_name,
            last_name=last_name,
        )
        messages.success(request, 'Account created successfully! Please sign in.')
        return redirect('login')

    return render(request, 'register.html')


def logout(request):
    if request.user.is_authenticated:
        auth.logout(request)
        messages.success(request, 'You have been logged out successfully.')
    return redirect('index')


def forgot_password(request):
    if request.method == 'POST':
        email = request.POST.get('email', '').strip()
        if not email:
            messages.error(request, 'Please enter your registered email address.')
        else:
            try:
                validate_email(email)
                messages.info(
                    request,
                    'If an account exists for that email, please contact support@ciphersmuseum.com or an administrator to reset your password.',
                )
            except ValidationError:
                messages.error(request, 'Please enter a valid email address.')
    return render(request, 'forgot_password.html')
