const form = document.querySelector('#planner-form');
const input = document.querySelector('#completed');
const button = document.querySelector('#submit');
const message = document.querySelector('#message');
const summary = document.querySelector('#summary');
const results = document.querySelector('#results');
const version = document.querySelector('#version');
const canary = document.querySelector('#canary');

async function loadStatus() {
  try {
    const response = await fetch('/canary/status');
    if (!response.ok) throw new Error('status unavailable');
    const status = await response.json();
    canary.textContent = `Service online · v2 traffic ${status.v2_percent}%`;
  } catch {
    canary.textContent = 'Service status unavailable';
  }
}

function addCourse(course) {
  const card = document.createElement('article');
  card.className = 'course';
  const code = document.createElement('strong');
  code.textContent = course.course_id || 'Course';
  const title = document.createElement('h3');
  title.textContent = course.course_name || course.title || course.name || course.course_id || 'Untitled course';
  const details = document.createElement('p');
  details.textContent = [course.department, course.credits != null ? `${course.credits} credits` : null].filter(Boolean).join(' · ');
  const prerequisites = document.createElement('p');
  prerequisites.textContent = `Prerequisites: ${(course.prerequisites || []).join(', ') || 'None listed'}`;
  card.append(code, title, details, prerequisites);
  results.append(card);
}

form.addEventListener('submit', async (event) => {
  event.preventDefault();
  const completed_courses = [...new Set(input.value.split(/[\s,;]+/).map(value => value.trim().toUpperCase()).filter(Boolean))];
  button.disabled = true;
  message.textContent = '';
  summary.textContent = 'Checking the catalog…';
  results.replaceChildren();
  version.hidden = true;
  try {
    const response = await fetch('/courses/recommendations', {
      method: 'POST',
      headers: {'Content-Type': 'application/json'},
      body: JSON.stringify({completed_courses})
    });
    const data = await response.json();
    if (!response.ok) throw new Error(data.detail || `Request failed (${response.status})`);
    const courses = data.recommended_courses || [];
    summary.textContent = `${courses.length} course${courses.length === 1 ? '' : 's'} available based on your completed courses.`;
    if (courses.length) courses.forEach(addCourse);
    else results.textContent = 'No eligible courses were found for this selection.';
    const servedBy = response.headers.get('X-Service-Version');
    if (servedBy) { version.textContent = `Served by ${servedBy}`; version.hidden = false; }
  } catch (error) {
    summary.textContent = 'Could not load recommendations.';
    message.textContent = error.message;
  } finally {
    button.disabled = false;
    loadStatus();
  }
});

loadStatus();
