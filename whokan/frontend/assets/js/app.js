/**
 * Main application script for WhoKan
 * This file contains common functions and utilities for the frontend
 */

// Check if user is authenticated
function isAuthenticated() {
    return localStorage.getItem('token') !== null;
}

// Redirect to login if not authenticated
function requireAuth() {
    if (!isAuthenticated()) {
        window.location.href = '/login.html';
        return false;
    }
    return true;
}

// Redirect to dashboard if already authenticated
function redirectIfAuthenticated() {
    if (isAuthenticated()) {
        window.location.href = '/dashboard.html';
        return true;
    }
    return false;
}

// Show error message
function showError(message, elementId = 'error-message') {
    const errorElement = document.getElementById(elementId);
    if (errorElement) {
        errorElement.textContent = message;
        errorElement.classList.remove('hidden');
        
        // Auto-hide after 5 seconds
        setTimeout(() => {
            errorElement.classList.add('hidden');
        }, 5000);
    } else {
        console.error(message);
    }
}

// Show success message
function showSuccess(message, elementId = 'success-message') {
    const successElement = document.getElementById(elementId);
    if (successElement) {
        successElement.textContent = message;
        successElement.classList.remove('hidden');
        
        // Auto-hide after 5 seconds
        setTimeout(() => {
            successElement.classList.add('hidden');
        }, 5000);
    } else {
        console.log(message);
    }
}

// Make text from users safe to put in HTML, including in "quoted" attributes
function escapeHtml(value) {
    return String(value ?? '').replace(/[&<>"']/g, char => (
        { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[char]
    ));
}

// Format date to locale string
function formatDate(dateString) {
    const date = new Date(dateString);
    return date.toLocaleString();
}

// "edited" after a date, when it was
function editedMark(item) {
    return item.edited_at ? ' · edited' : '';
}

// Edit and delete buttons for something the current user may change
function ownerButtons(item) {
    const me = getCurrentUser();
    if (!me) return '';
    const mine = item.author_id === me.id;
    const style = 'text-xs text-gray-500 hover:text-indigo-700 hover:underline';
    return (mine ? `<button type="button" data-action="edit" class="${style}">Edit</button>` : '')
        + (mine || me.is_admin ? `<button type="button" data-action="delete" class="${style}">Delete</button>` : '');
}

// Swap a paragraph for a text box until the change is saved or cancelled
function editInPlace(paragraph, text, maxLength, save) {
    if (paragraph.nextElementSibling?.matches('form.edit-in-place')) return;
    const form = document.createElement('form');
    form.className = 'edit-in-place mt-1';
    form.innerHTML = `
        <textarea rows="2" required maxlength="${maxLength}" aria-label="Edit" class="block w-full p-2 text-sm border border-gray-300 rounded-md"></textarea>
        <div class="mt-1 flex gap-3 text-xs">
            <button type="submit" class="font-medium text-indigo-600 hover:underline">Save</button>
            <button type="button" class="text-gray-500 hover:underline">Cancel</button>
        </div>
    `;
    const box = form.querySelector('textarea');
    box.value = text;
    const close = () => { form.remove(); paragraph.classList.remove('hidden'); };
    form.querySelector('button[type=button]').addEventListener('click', close);
    form.addEventListener('submit', async event => {
        event.preventDefault();
        if (!box.value.trim()) return;
        try {
            await save(box.value.trim());
            close();
        } catch (error) {
            showError(error.message);
        }
    });
    paragraph.classList.add('hidden');
    paragraph.after(form);
    box.focus();
}

// Include HTML components
async function includeHTML() {
    await Promise.all(Array.from(document.getElementsByTagName('include')).map(async include => {
        try {
            const response = await fetch(include.getAttribute('src'));
            if (!response.ok) throw new Error(`status ${response.status}`);
            include.insertAdjacentHTML('afterend', await response.text());
        } catch (error) {
            console.error('Error loading a component:', error);
        } finally {
            include.remove();
        }
    }));
}

// Set up the navigation bar, once it is on the page
function initNavbar() {
    const page = window.location.pathname.split('/').pop().replace('.html', '');
    document.querySelectorAll('.nav-link').forEach(link => {
        const current = link.dataset.page === page;
        link.classList.toggle('nav-current', current);
        if (current) link.setAttribute('aria-current', 'page');
    });
    document.querySelectorAll('.logout-button').forEach(button => button.addEventListener('click', logout));

    const bell = document.getElementById('notifications-button');
    if (!bell || !isAuthenticated()) return;
    const panel = document.getElementById('notifications-panel');
    bell.addEventListener('click', toggleNotifications);
    document.addEventListener('click', event => {
        if (!panel.contains(event.target) && !bell.contains(event.target)) closeNotifications();
    });
    document.addEventListener('keydown', event => {
        if (event.key === 'Escape') closeNotifications();
    });
    refreshNotifications();
    setInterval(() => { if (!document.hidden) refreshNotifications(); }, 60000);
}

async function refreshNotifications() {
    let news;
    try {
        news = await api.getNotifications();
    } catch (error) {
        return null;  // The next try may work
    }
    const count = document.getElementById('notifications-count');
    count.textContent = news.unread > 99 ? '99+' : news.unread;
    count.classList.toggle('hidden', news.unread === 0);
    document.getElementById('notifications-button')
        .setAttribute('aria-label', `Notifications, ${news.unread} unread`);
    return news;
}

function closeNotifications() {
    document.getElementById('notifications-panel').classList.add('hidden');
    document.getElementById('notifications-button').setAttribute('aria-expanded', 'false');
}

async function toggleNotifications() {
    const panel = document.getElementById('notifications-panel');
    if (!panel.classList.contains('hidden')) {
        closeNotifications();
        return;
    }
    const news = await refreshNotifications();
    if (!news) return;
    panel.innerHTML = news.items.map(item => `
        <a href="${escapeHtml(item.link)}" class="block px-4 py-3 text-sm hover:bg-gray-50 ${item.read_at ? 'text-gray-500' : 'text-gray-900 font-medium'}">
            ${escapeHtml(item.text)}
            <span class="block text-xs font-normal text-gray-400">${formatDate(item.created_at)}</span>
        </a>`).join('') || '<p class="px-4 py-6 text-sm text-center text-gray-500">Nothing yet.</p>';
    panel.classList.remove('hidden');
    document.getElementById('notifications-button').setAttribute('aria-expanded', 'true');
    if (news.unread) {
        await api.markNotificationsRead();
        refreshNotifications();
    }
}

// Execute when DOM is fully loaded
document.addEventListener('DOMContentLoaded', async () => {
    await includeHTML();
    initNavbar();
    
    // Initialize current user if applicable
    if (isAuthenticated()) {
        initCurrentUser();
    }
});

// Initialize current user data
async function initCurrentUser() {
    try {
        // Set loading state if needed
        
        const currentUser = await api.getCurrentUser();
        
        // Store in session storage for easy access across pages
        sessionStorage.setItem('currentUser', JSON.stringify(currentUser));
        
        // Update UI elements with user data
        const userNameElements = document.querySelectorAll('.current-user-name');
        userNameElements.forEach(element => {
            element.textContent = currentUser.name;
        });
        document.querySelectorAll('.admin-link').forEach(link => link.classList.toggle('hidden', !currentUser.is_admin));
        
        askToConfirmEmail(currentUser);
        
        // Dispatch event for components that need current user data
        const event = new CustomEvent('userLoaded', { detail: currentUser });
        document.dispatchEvent(event);
        
        return currentUser;
    } catch (error) {
        console.error('Error initializing user:', error);
        // If error is auth-related, redirect to login
        if (error.message === 'Unauthorized') {
            window.location.href = '/login.html';
        }
        return null;
    }
}

// A reminder on every page until the address is confirmed
function askToConfirmEmail(user) {
    const nav = document.querySelector('nav');
    if (user.email_verified !== false || !nav) return;
    const bar = document.createElement('div');
    bar.id = 'confirm-email-bar';
    bar.setAttribute('role', 'status');
    bar.className = 'bg-yellow-50 border-b border-yellow-200 px-4 py-2 text-sm text-center text-yellow-900 break-words';
    bar.innerHTML = `Please confirm your email address with the link we sent to ${escapeHtml(user.email)}.
        <button type="button" class="ml-1 font-medium underline">Send it again</button>`;
    bar.querySelector('button').addEventListener('click', async event => {
        event.target.disabled = true;
        try {
            bar.textContent = (await api.sendConfirmation()).detail;
        } catch (error) {
            bar.textContent = error.message;
        }
    });
    nav.after(bar);
}

// Get current user data
function getCurrentUser() {
    const userData = sessionStorage.getItem('currentUser');
    return userData ? JSON.parse(userData) : null;
}

// Handle logout
function logout() {
    api.clearToken();
    sessionStorage.removeItem('currentUser');
    window.location.href = '/login.html';
}
