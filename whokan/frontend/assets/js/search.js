// assets/js/search.js

/**
 * Search functionality for WhoKan
 */

// Initialize search page
async function initSearchPage() {
    // Check authentication
    if (!requireAuth()) return;
    
    // Set up search form
    const searchForm = document.getElementById('search-form');
    if (searchForm) {
        searchForm.addEventListener('submit', handleSearch);
        document.getElementById('search-more').addEventListener('click', loadPeople);
        document.getElementById('ask-anyone-button').addEventListener('click', () => showHelpRequestModal());
        loadPeople();
    }
    
    // Set up help request modal
    setupHelpRequestModal();
}

const SEARCH_PAGE = 20;
let searchTerm = '';
let foundUsers = [];

// Handle search form submission
async function handleSearch(event) {
    event.preventDefault();
    searchTerm = document.getElementById('search-term').value.trim();
    foundUsers = [];
    document.getElementById('search-results').innerHTML = '';
    await loadPeople();
}

// Load the next page of people
async function loadPeople() {
    const show = (id, visible) => document.getElementById(id).classList.toggle('hidden', !visible);
    show('search-no-results', false);
    show('search-more', false);
    show('search-loading', true);
    try {
        const users = await api.searchUsers(searchTerm, SEARCH_PAGE, foundUsers.length);
        foundUsers.push(...users);
        document.getElementById('search-results').append(...users.map(renderPerson));
        show('search-results', foundUsers.length > 0);
        document.getElementById('search-no-results').textContent = searchTerm
            ? 'Nobody has listed that skill yet. You can still ask everyone.'
            : 'Nobody else has joined yet.';
        show('search-no-results', foundUsers.length === 0);
        show('search-more', users.length === SEARCH_PAGE);
    } catch (error) {
        showError(error.message || 'Error performing search. Please try again.');
    } finally {
        show('search-loading', false);
    }
}

function endorseLabel(skill) {
    return `👍${skill.endorsements ? ' ' + skill.endorsements : ''}`;
}

// Render one person found
function renderPerson(user) {
    const item = document.createElement('li');
    item.className = 'py-4 flex animate-fadeIn';
    item.innerHTML = `
        <div class="w-12 h-12 flex-shrink-0 rounded-full bg-indigo-100 text-indigo-700 text-lg font-medium flex items-center justify-center" aria-hidden="true">${escapeHtml([...user.name][0].toUpperCase())}</div>
        <div class="ml-4 flex-1 min-w-0">
            <div class="flex items-center justify-between gap-2">
                <h4 class="text-sm font-medium text-gray-900 break-words">${escapeHtml(user.name)}</h4>
                <span class="text-sm text-green-600 font-medium">Helped ${user.helped_count} ${user.helped_count === 1 ? 'time' : 'times'}</span>
            </div>
            <p class="text-sm text-gray-500 break-words">${escapeHtml(user.title || 'No title')} · ${escapeHtml(user.company || 'No company')}</p>
            <div class="mt-2 flex flex-wrap gap-1">
                ${user.skills.map(skill => {
                    const query = `skill_id=${encodeURIComponent(skill.id)}&skill_name=${encodeURIComponent(skill.name)}`;
                    return `<span class="inline-flex items-center gap-1 px-2.5 py-0.5 rounded-full text-xs font-medium bg-blue-100 text-blue-800">
                        ${escapeHtml(skill.name)}
                        <button type="button" data-endorse="${escapeHtml(skill.id)}" aria-pressed="${skill.endorsed}" title="Endorse this skill" class="endorse-button">${endorseLabel(skill)}</button>
                        <a href="/forum.html?${query}" title="Forum" class="text-blue-500 hover:text-blue-700">📋</a>
                        <a href="/chat.html?${query}" title="Chat" class="text-blue-500 hover:text-blue-700">💬</a>
                    </span>`;
                }).join('')}
            </div>
        </div>
        ${user.skills.length ? `<div class="ml-2">
            <button type="button" class="request-help-button inline-flex items-center px-3 py-1.5 border border-transparent text-xs font-medium rounded-md shadow-sm text-white bg-indigo-600 hover:bg-indigo-700 focus:outline-none focus:ring-2 focus:ring-offset-2 focus:ring-indigo-500">
                Request Help
            </button>
        </div>` : ''}
    `;
    item.querySelector('.request-help-button')?.addEventListener('click', () => showHelpRequestModal(user));
    item.querySelectorAll('[data-endorse]').forEach(button => button.addEventListener('click', async () => {
        const skill = user.skills.find(s => s.id === button.dataset.endorse);
        button.disabled = true;
        try {
            Object.assign(skill, await api.toggleEndorsement(user.id, skill.id));
            button.textContent = endorseLabel(skill);
            button.setAttribute('aria-pressed', skill.endorsed);
        } catch (error) {
            showError(error.message);
        } finally {
            button.disabled = false;
        }
    }));
    return item;
}

// Set up help request modal
function setupHelpRequestModal() {
    const modal = document.getElementById('help-request-modal');
    const closeButton = document.getElementById('close-request-modal');
    const form = document.getElementById('help-request-form');
    
    if (!modal || !closeButton || !form) return;
    
    // Close modal when clicking the close button
    closeButton.addEventListener('click', () => {
        modal.classList.add('hidden');
    });
    
    // Close modal when clicking outside
    window.addEventListener('click', (event) => {
        if (event.target === modal) {
            modal.classList.add('hidden');
        }
    });
    
    // Handle form submission
    form.addEventListener('submit', handleHelpRequestSubmit);
}

// Ask one person about a skill of theirs, or everyone about any skill
function showHelpRequestModal(user = null) {
    document.getElementById('helper-name').textContent = user ? user.name : 'anyone who can help';
    document.getElementById('helper-id').value = user ? user.id : '';

    const skillSelect = document.getElementById('skill-select');
    skillSelect.replaceChildren(...(user ? user.skills : []).map(skill => new Option(skill.name, skill.id)));
    document.getElementById('skill-select-field').classList.toggle('hidden', !user);

    const skillName = document.getElementById('skill-name');
    skillName.value = user ? '' : document.getElementById('search-term').value.trim();
    skillName.required = !user;
    document.getElementById('skill-name-field').classList.toggle('hidden', Boolean(user));

    document.getElementById('help-request-modal').classList.remove('hidden');
}

// Handle help request form submission
async function handleHelpRequestSubmit(event) {
    event.preventDefault();
    
    const helperId = document.getElementById('helper-id').value;
    const skillId = document.getElementById('skill-select').value;
    const description = document.getElementById('request-description').value.trim();
    
    if (!description) {
        alert('Please describe your request.');
        return;
    }
    
    const submitButton = document.getElementById('submit-request-button');
    submitButton.disabled = true;
    
    try {
        const requestData = helperId
            ? { skill_id: skillId, description, addressed_to_id: helperId }
            : { skill_name: document.getElementById('skill-name').value.trim(), description };
        
        await api.createHelpRequest(requestData);
        
        // Success
        document.getElementById('help-request-modal').classList.add('hidden');
        alert('Request sent. You can follow it on your dashboard.');
        
        // Reset form
        document.getElementById('request-description').value = '';
    } catch (error) {
        console.error('Error submitting help request:', error);
        alert(error.message || 'Failed to submit help request. Please try again later.');
    } finally {
        submitButton.disabled = false;
    }
}

// Initialize the search page
document.addEventListener('DOMContentLoaded', initSearchPage);
