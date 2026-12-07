
const socket = io();

let currentProject = null;
let currentTask = null;


// API helper
async function api(url, method = "GET", data = null) {
    const options = { method };

    if (data !== null) {
        options.headers = {
            "Content-Type": "application/json"
        };
        options.body = JSON.stringify(data);
    }

    const response = await fetch(url, options);
    const result = await response.json();

    if (!response.ok) {
        throw new Error(result.error || "Something went wrong");
    }

    return result;
}


// Create project
async function createProject() {
    const name = document.getElementById("projectName").value.trim();
    const description =
        document.getElementById("projectDescription").value.trim();

    if (!name) {
        alert("Enter project name");
        return;
    }

    try {
        await api("/api/projects", "POST", {
            name,
            description
        });

        alert("Project created successfully!");
        location.reload();

    } catch (error) {
        alert(error.message);
    }
}


// Open project
async function openProject(id, name) {
    currentProject = id;

    document.getElementById("boardSection").style.display = "block";
    document.getElementById("boardTitle").textContent =
        "Project: " + name;

    socket.emit("join-project", { project_id: id });

    await loadMembers();
    await loadTasks();

    document.getElementById("boardSection").scrollIntoView({
        behavior: "smooth"
    });
}


// Add member
async function addMember() {
    if (!currentProject) return;

    const username =
        document.getElementById("memberUsername").value.trim();

    if (!username) {
        alert("Enter username");
        return;
    }

    try {
        await api(
            `/api/projects/${currentProject}/members`,
            "POST",
            { username }
        );

        document.getElementById("memberUsername").value = "";
        alert("Member added successfully");

        await loadMembers();

    } catch (error) {
        alert(error.message);
    }
}


// Load members
async function loadMembers() {
    if (!currentProject) return;

    try {
        const members = await api(
            `/api/projects/${currentProject}/members`
        );

        const container = document.getElementById("members");
        const select = document.getElementById("taskAssignee");

        container.replaceChildren();
        select.replaceChildren();

        const unassigned = document.createElement("option");
        unassigned.value = "";
        unassigned.textContent = "Unassigned";
        select.appendChild(unassigned);

        members.forEach(member => {
            const p = document.createElement("p");
            p.textContent = "👤 " + member.username;
            container.appendChild(p);

            const option = document.createElement("option");
            option.value = member.id;
            option.textContent = member.username;
            select.appendChild(option);
        });

    } catch (error) {
        alert(error.message);
    }
}


// Create task
async function createTask() {
    if (!currentProject) return;

    const title = document.getElementById("taskTitle").value.trim();
    const description =
        document.getElementById("taskDescription").value.trim();

    const assigned_to =
        document.getElementById("taskAssignee").value;

    if (!title) {
        alert("Enter task title");
        return;
    }

    try {
        await api(
            `/api/projects/${currentProject}/tasks`,
            "POST",
            { title, description, assigned_to }
        );

        document.getElementById("taskTitle").value = "";
        document.getElementById("taskDescription").value = "";

        alert("Task created successfully");
        await loadTasks();

    } catch (error) {
        alert(error.message);
    }
}


// Load task cards
async function loadTasks() {
    if (!currentProject) return;

    try {
        const tasks = await api(
            `/api/projects/${currentProject}/tasks`
        );

        const columns = {
            "To Do": document.getElementById("todo"),
            "In Progress": document.getElementById("progress"),
            "Done": document.getElementById("done")
        };

        Object.values(columns).forEach(column => {
            column.replaceChildren();
        });

        tasks.forEach(task => {
            const card = document.createElement("div");
            card.className = "task-card";

            const title = document.createElement("h4");
            title.textContent = task.title;

            const description = document.createElement("p");
            description.textContent = task.description || "";

            const assignee = document.createElement("p");
            assignee.textContent = "Assigned to: " + task.assignee;

            const status = document.createElement("select");

            ["To Do", "In Progress", "Done"].forEach(value => {
                const option = document.createElement("option");
                option.value = value;
                option.textContent = value;
                status.appendChild(option);
            });

            status.value = task.status;

            status.addEventListener("change", async () => {
                try {
                    await api(`/api/tasks/${task.id}`, "PATCH", {
                        status: status.value
                    });
                    await loadTasks();
                } catch (error) {
                    alert(error.message);
                }
            });

            const commentButton = document.createElement("button");
            commentButton.textContent = "💬 Comments";

            commentButton.addEventListener("click", () => {
                openComments(task.id);
            });

            card.append(title, description, assignee, status, commentButton);

            (columns[task.status] || columns["To Do"]).appendChild(card);
        });

    } catch (error) {
        alert(error.message);
    }
}


// Open comments
async function openComments(taskId) {
    currentTask = taskId;

    document.getElementById("commentModal").style.display = "flex";

    await loadComments();
}


// Load comments
async function loadComments() {
    if (!currentTask) return;

    try {
        const comments = await api(
            `/api/tasks/${currentTask}/comments`
        );

        const container = document.getElementById("commentList");
        container.replaceChildren();

        comments.forEach(comment => {
            const item = document.createElement("div");
            item.className = "comment";

            const username = document.createElement("strong");
            username.textContent = comment.username;

            const message = document.createElement("p");
            message.textContent = comment.message;

            const time = document.createElement("small");
            time.textContent = comment.time;

            item.append(username, message, time);
            container.appendChild(item);
        });

    } catch (error) {
        alert(error.message);
    }
}


// Add comment
async function addComment() {
    const input = document.getElementById("commentInput");
    const message = input.value.trim();

    if (!message || !currentTask) return;

    try {
        await api(
            `/api/tasks/${currentTask}/comments`,
            "POST",
            { message }
        );

        input.value = "";
        await loadComments();

    } catch (error) {
        alert(error.message);
    }
}


// Close comment window
function closeComments() {
    document.getElementById("commentModal").style.display = "none";
    currentTask = null;
}


// Load notifications
async function loadNotifications() {
    try {
        const items = await api("/api/notifications");
        const container = document.getElementById("notifications");

        container.replaceChildren();

        if (!items.length) {
            container.textContent = "No notifications yet.";
            return;
        }

        items.forEach(item => {
            const div = document.createElement("div");
            div.className = "notification-item";

            const message = document.createElement("span");
            message.textContent = item.message;

            div.appendChild(message);

            if (!item.is_read) {
                const button = document.createElement("button");
                button.textContent = "Mark as read";

                button.addEventListener("click", async () => {
                    try {
                        await api(
                            `/api/notifications/${item.id}/read`,
                            "POST"
                        );
                        await loadNotifications();
                    } catch (error) {
                        alert(error.message);
                    }
                });

                div.appendChild(button);
            }

            container.appendChild(div);
        });

    } catch (error) {
        console.error(error);
    }
}


// Real-time project updates
socket.on("project-update", data => {
    console.log(data.message);

    if (currentProject) {
        loadTasks();
    }
});


// Real-time notifications
socket.on("notification", data => {
    alert("🔔 " + data.message);
    loadNotifications();
});


// Initial loading
loadNotifications();
