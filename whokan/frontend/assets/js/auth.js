/**
 * Authentication related functions for WhoKan
 */

// Handle login form submission
async function handleLogin(event) {
    event.preventDefault();
    
    const email = document.getElementById('email').value;
    const password = document.getElementById('password').value;
    
    if (!email || !password) {
        showError('Please enter both email and password.');
        return;
    }
    
    try {
        document.getElementById('login-button').disabled = true;
        document.getElementById('login-spinner').classList.remove('hidden');
        
        await api.login(email, password);
        
        // Redirect to dashboard on successful login
        window.location.href = '/dashboard.html';
    } catch (error) {
        showError(error.message || 'Login failed. Please check your credentials.');
    } finally {
        document.getElementById('login-button').disabled = false;
        document.getElementById('login-spinner').classList.add('hidden');
    }
}

// Handle registration form submission
async function handleRegister(event) {
    event.preventDefault();
    
    const name = document.getElementById('name').value;
    const email = document.getElementById('email').value;
    const password = document.getElementById('password').value;
    const confirmPassword = document.getElementById('confirm-password').value;
    const title = document.getElementById('title').value;
    const company = document.getElementById('company').value;
    
    if (!name || !email || !password) {
        showError('Please fill in all required fields.');
        return;
    }
    
    if (password !== confirmPassword) {
        showError('Passwords do not match.');
        return;
    }
    
    try {
        document.getElementById('register-button').disabled = true;
        document.getElementById('register-spinner').classList.remove('hidden');
        
        const userData = {
            name,
            email,
            password,
            title,
            company
        };
        
        const user = await api.register(userData);
        
        // Show success message
        showSuccess(user.email_verified === false
            ? 'Welcome! We sent you an email to confirm your address. Redirecting to login page...'
            : 'Registration successful! Redirecting to login page...');
        
        // Redirect to login page after a short delay
        setTimeout(() => {
            window.location.href = '/login.html';
        }, 2000);
    } catch (error) {
        showError(error.message || 'Registration failed. Please try again.');
    } finally {
        document.getElementById('register-button').disabled = false;
        document.getElementById('register-spinner').classList.add('hidden');
    }
}

// The link in an email ends with #token
const mailToken = () => window.location.hash.slice(1);

// Ask for a link to choose a new password
async function handleForgot(event) {
    event.preventDefault();
    const button = document.getElementById('forgot-button');
    button.disabled = true;
    try {
        const answer = await api.forgotPassword(document.getElementById('email').value.trim());
        document.getElementById('forgot-form').classList.add('hidden');
        const sent = document.getElementById('forgot-sent');
        sent.textContent = `${answer.detail} The link in it works for an hour. If nothing comes, look in your spam folder.`;
        sent.classList.remove('hidden');
    } catch (error) {
        showError(error.message);
    } finally {
        button.disabled = false;
    }
}

// Choose the new password
async function handleReset(event) {
    event.preventDefault();
    const password = document.getElementById('password').value;
    if (password !== document.getElementById('confirm-password').value) {
        showError('Passwords do not match.');
        return;
    }
    const button = document.getElementById('reset-button');
    button.disabled = true;
    try {
        await api.resetPassword(mailToken(), password);
        api.clearToken();
        sessionStorage.removeItem('currentUser');
        showSuccess('Your password is changed. Redirecting to login page...');
        setTimeout(() => { window.location.href = '/login.html'; }, 2000);
    } catch (error) {
        showError(error.message);
        button.disabled = false;
    }
}

function initResetPage() {
    const choosing = Boolean(mailToken());
    document.getElementById(choosing ? 'reset-form' : 'forgot-form').classList.remove('hidden');
    document.getElementById('page-title').textContent = choosing ? 'Choose a New Password' : 'Forgot Your Password?';
}

async function initConfirmPage() {
    const message = document.getElementById('confirm-message');
    try {
        await api.confirmEmail(mailToken());
        message.textContent = 'Thank you! Your email address is confirmed.';
    } catch (error) {
        message.textContent = `${error.message} You can do that on any page once you're signed in.`;
    }
    document.getElementById('continue-link').classList.remove('hidden');
}

// Initialize auth pages
document.addEventListener('DOMContentLoaded', () => {
    // Check if we're on the login page
    const loginForm = document.getElementById('login-form');
    if (loginForm) {
        redirectIfAuthenticated();
        loginForm.addEventListener('submit', handleLogin);
    }
    
    if (document.getElementById('reset-form')) {
        initResetPage();
        window.addEventListener('hashchange', () => window.location.reload());
        document.getElementById('forgot-form').addEventListener('submit', handleForgot);
        document.getElementById('reset-form').addEventListener('submit', handleReset);
    }
    if (document.getElementById('confirm-message')) initConfirmPage();

    // Check if we're on the register page
    const registerForm = document.getElementById('register-form');
    if (registerForm) {
        redirectIfAuthenticated();
        registerForm.addEventListener('submit', handleRegister);
    }
});
