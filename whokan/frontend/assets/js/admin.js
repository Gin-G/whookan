// assets/js/admin.js

/**
 * Admin page. The server checks that the user is an admin; this only draws it.
 */

const USERS_PAGE = 50;
let usersShown = 0;

const adminButton = (action, label) =>
    `<button type="button" data-action="${action}" class="px-3 py-1 border border-gray-300 rounded-md text-xs font-medium hover:bg-gray-50">${label}</button>`;

// Run something, showing what went wrong if it fails
async function attempt(work) {
    try {
        await work();
    } catch (error) {
        showError(error.message);
        window.scrollTo(0, 0);
    }
}

function renderUser(user) {
    const item = document.createElement('li');
    item.className = 'py-3 flex flex-wrap items-center justify-between gap-2';
    const self = user.id === getCurrentUser()?.id;
    const marks = [user.is_admin && 'admin', !user.is_active && 'suspended', !user.email_verified_at && 'email not confirmed', self && 'you'].filter(Boolean);
    item.innerHTML = `
        <div class="min-w-0">
            <p class="text-sm font-medium text-gray-900 break-words">${escapeHtml(user.name)}${marks.length ? ` (${marks.join(', ')})` : ''}</p>
            <p class="text-xs text-gray-500 break-words">${escapeHtml(user.email)} · joined ${formatDate(user.created_at)}</p>
        </div>
        ${self ? '' : `<div class="flex gap-2">
            ${adminButton('admin', user.is_admin ? 'Remove admin' : 'Make admin')}
            ${adminButton('active', user.is_active ? 'Suspend' : 'Restore')}
            ${adminButton('delete', 'Delete')}
        </div>`}
    `;
    item.addEventListener('click', event => attempt(async () => {
        const action = event.target.dataset.action;
        if (action === 'admin') {
            if (!user.is_admin && !confirm(`Make ${user.name} an admin? They'll be able to do everything on this page.`)) return;
            item.replaceWith(renderUser(await api.adminUpdateUser(user.id, { is_admin: !user.is_admin })));
        } else if (action === 'active') {
            item.replaceWith(renderUser(await api.adminUpdateUser(user.id, { is_active: !user.is_active })));
        } else if (action === 'delete') {
            if (!confirm(`Delete ${user.name} and everything they posted? This cannot be undone.`)) return;
            await api.adminDeleteUser(user.id);
            await Promise.all([loadUsers(), loadSkills(), loadContent()]);
        }
    }));
    return item;
}

async function loadUsers(more = false) {
    const list = document.getElementById('admin-users');
    if (!more) usersShown = 0;
    const users = await api.adminUsers(document.getElementById('user-search').value.trim(), USERS_PAGE, usersShown);
    if (!more) list.replaceChildren();
    list.append(...users.map(renderUser));
    usersShown += users.length;
    document.getElementById('more-users').classList.toggle('hidden', users.length < USERS_PAGE);
}

async function loadSkills() {
    const skills = await api.adminSkills();
    for (const id of ['merge-from', 'merge-into']) {
        document.getElementById(id).replaceChildren(
            ...skills.map(skill => new Option(`${skill.name} (${skill.users})`, skill.id)));
    }
}

async function mergeSkills(event) {
    event.preventDefault();
    const from = document.getElementById('merge-from');
    const into = document.getElementById('merge-into');
    if (from.value === into.value) throw new Error('Choose two different skills');
    const names = [from, into].map(select => select.selectedOptions[0].text);
    if (!confirm(`Move everything from ${names[0]} into ${names[1]}, and remove the first? This cannot be undone.`)) return;
    await api.adminMergeSkill(from.value, into.value);
    await Promise.all([loadSkills(), loadContent()]);
}

async function loadContent() {
    const items = await api.adminContent();
    const list = document.getElementById('admin-content');
    list.innerHTML = items.length ? '' : '<li class="py-3 text-sm text-gray-500">Nothing has been posted.</li>';
    list.append(...items.map(entry => {
        const item = document.createElement('li');
        item.className = 'py-3 flex items-start justify-between gap-2';
        item.innerHTML = `
            <div class="min-w-0">
                <p class="text-sm text-gray-900 break-words">${escapeHtml(entry.text)}</p>
                <p class="text-xs text-gray-500">${escapeHtml(entry.author_name)}, ${escapeHtml(entry.kind)} in ${escapeHtml(entry.skill_name)} · ${formatDate(entry.created_at)}</p>
            </div>
            ${adminButton('delete', 'Delete')}
        `;
        item.querySelector('button').addEventListener('click', () => attempt(async () => {
            if (!confirm(`Delete this ${entry.kind}?`)) return;
            await api.adminDeleteContent(entry.path);
            await loadContent();
        }));
        return item;
    }));
}

document.addEventListener('DOMContentLoaded', () => {
    if (!requireAuth()) return;
    document.addEventListener('userLoaded', event => {
        if (!event.detail.is_admin) {
            window.location.href = '/dashboard.html';
            return;
        }
        attempt(() => Promise.all([loadUsers(), loadSkills(), loadContent()]));
    });
    document.getElementById('user-search-form').addEventListener('submit', event => {
        event.preventDefault();
        attempt(() => loadUsers());
    });
    document.getElementById('more-users').addEventListener('click', () => attempt(() => loadUsers(true)));
    document.getElementById('merge-form').addEventListener('submit', event => attempt(() => mergeSkills(event)));
});
