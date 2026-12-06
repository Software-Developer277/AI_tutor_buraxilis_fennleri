const appRoot = document.getElementById("app");

// ---------------------------------------------------------------- utilities

async function api(path, { method = "GET", body } = {}) {
  const res = await fetch(path, {
    method,
    headers: { "Content-Type": "application/json" },
    body: body ? JSON.stringify(body) : undefined,
    credentials: "same-origin",
  });
  const data = await res.json().catch(() => ({}));
  if (!res.ok) throw new Error(data.error || "Xəta baş verdi");
  return data;
}

// Mətni həmişə textContent ilə yazırıq (XSS-dən qorunmaq üçün)
function h(tag, props = {}, ...children) {
  const node = document.createElement(tag);
  for (const [key, value] of Object.entries(props)) {
    if (value === undefined || value === null || value === false) continue;
    if (key === "class") node.className = value;
    else if (key.startsWith("on")) node.addEventListener(key.slice(2), value);
    else if (key in node && typeof value !== "string") node[key] = value;
    else node.setAttribute(key, value);
  }
  for (const child of children.flat()) {
    if (child === null || child === undefined || child === false) continue;
    node.append(child instanceof Node ? child : document.createTextNode(String(child)));
  }
  return node;
}

function show(...nodes) {
  appRoot.replaceChildren(...nodes);
  window.scrollTo(0, 0);
}

function header(right = []) {
  return h("header", { class: "topbar" },
    h("strong", {}, "Edu Core"),
    h("div", { class: "topbar-right" }, ...right));
}

// ---------------------------------------------------------------- auth

function authView(mode = "login") {
  const isRegister = mode === "register";
  const errorBox = h("div", { class: "error", style: "display:none" });

  const nameInput = h("input", { placeholder: "Ad və soyad", autocomplete: "name" });
  const usernameInput = h("input", { placeholder: "İstifadəçi adı", autocomplete: "username" });
  const passwordInput = h("input", {
    type: "password",
    placeholder: isRegister ? "Şifrə (ən azı 6 simvol)" : "Şifrə",
    autocomplete: isRegister ? "new-password" : "current-password",
  });

  async function submit(event) {
    event.preventDefault();
    errorBox.style.display = "none";
    const body = { username: usernameInput.value, password: passwordInput.value };
    if (isRegister) body.name = nameInput.value;
    try {
      await api(isRegister ? "/api/register" : "/api/login", { method: "POST", body });
      await dashboard();
    } catch (err) {
      errorBox.textContent = err.message;
      errorBox.style.display = "block";
    }
  }

  show(h("main", { class: "auth-wrap" },
    h("section", { class: "card auth" },
      h("h1", {}, "Edu Core"),
      h("p", { class: "muted" }, "Buraxılış imtahanına hazırlıq: Azərbaycan dili, riyaziyyat, ingilis dili"),
      h("div", { class: "tabs" },
        h("button", { class: isRegister ? "" : "active", onclick: () => authView("login") }, "Giriş"),
        h("button", { class: isRegister ? "active" : "", onclick: () => authView("register") }, "Qeydiyyat")),
      h("form", { onsubmit: submit },
        isRegister ? nameInput : null,
        usernameInput,
        passwordInput,
        errorBox,
        h("button", { type: "submit", class: "primary" }, isRegister ? "Qeydiyyatdan keç" : "Daxil ol")))));
}

async function logout() {
  await api("/api/logout", { method: "POST" }).catch(() => {});
  authView("login");
}

// ---------------------------------------------------------------- dashboard

async function dashboard() {
  let data;
  try {
    data = await api("/api/subjects");
  } catch {
    return authView("login");
  }
  const me = await api("/api/me");
  const { resume, subjects } = data;

  const resumeButton = resume ? h("button", {
    class: "primary",
    onclick: () => resume.type === "lesson" ? lessonView(resume.id) : examView(resume.subject),
  }, "Davam et") : null;

  show(
    header([h("span", { class: "muted" }, me.user.name), h("button", { onclick: logout }, "Çıxış")]),
    h("main", { class: "container" },
      h("section", { class: "card resume" },
        resume
          ? [h("p", {}, "Qaldığın yerdən davam et:"), h("h2", {}, resume.title), resumeButton]
          : h("h2", {}, "Bütün fənlər tamamlanıb! 🎉")),
      ...subjects.map(subjectCard)));
}

function subjectCard(subject) {
  const doneCount = subject.lessons.filter((l) => l.done).length;
  const { exam } = subject;

  let examBlock;
  if (exam.passed) {
    examBlock = h("span", { class: "badge ok" }, `İmtahan keçildi: ${Math.round(exam.best * 100)}%`);
  } else {
    examBlock = h("button", {
      disabled: !exam.unlocked,
      onclick: () => examView(subject.id),
    }, exam.unlocked
      ? (exam.best !== null ? `İmtahanı təkrar ver (son: ${Math.round(exam.best * 100)}%)` : "İmtahana başla")
      : "İmtahan dərslər bitdikdən sonra açılır 🔒");
  }

  return h("section", { class: "card" },
    h("h2", {}, subject.title),
    h("p", { class: "muted" }, `${doneCount}/${subject.lessons.length} dərs tamamlanıb`),
    h("ul", { class: "lessons" }, subject.lessons.map((lesson) =>
      h("li", {},
        h("button", {
          disabled: lesson.locked,
          onclick: () => lessonView(lesson.id),
        }, `${lesson.done ? "✔ " : ""}${lesson.title}${lesson.locked ? " 🔒" : ""}`)))),
    examBlock);
}

// ---------------------------------------------------------------- quiz building blocks

function questionBlock(question, index) {
  return h("fieldset", { class: "question" },
    h("legend", {}, `${index + 1}. ${question.q}`),
    question.options.map((option, optionIndex) =>
      h("label", { class: "opt" },
        h("input", { type: "radio", name: `q${index}`, value: String(optionIndex) }),
        h("span", {}, option))));
}

function collectAnswers(form, count) {
  const data = new FormData(form);
  const answers = [];
  for (let i = 0; i < count; i++) {
    const value = data.get(`q${i}`);
    if (value === null) return null;
    answers.push(Number(value));
  }
  return answers;
}

function reviewList(questions, result) {
  return result.review.map((item, i) => h("div", { class: `review ${item.correct ? "ok" : "bad"}` },
    h("strong", {}, `${i + 1}. ${questions[i].q}`),
    h("div", {}, item.correct
      ? "Düzgündür ✔"
      : `Səhv. Düzgün cavab: ${questions[i].options[item.answer]}`),
    h("div", { class: "muted" }, item.explanation)));
}

function mistakesOf(questions, answers, result) {
  return result.review
    .map((item, i) => item.correct ? null : {
      question: questions[i].q,
      chosen: questions[i].options[answers[i]],
      correct: questions[i].options[item.answer],
      explanation: item.explanation,
    })
    .filter(Boolean);
}

function aiButton(subjectId, mistakes, container) {
  if (!mistakes.length) return null;
  return h("button", {
    class: "ai-btn",
    onclick: async (event) => {
      const button = event.currentTarget;
      button.disabled = true;
      button.textContent = "Hazırlanır...";
      try {
        const res = await api("/api/ai/feedback", {
          method: "POST",
          body: { subject: subjectId, mistakes },
        });
        container.append(h("div", { class: "ai" },
          h("strong", {}, res.ai ? "🤖 AI müəllim izahı" : "İzah"),
          h("div", { class: "ai-text" }, res.feedback)));
        button.remove();
      } catch (err) {
        container.append(h("div", { class: "error" }, err.message));
        button.disabled = false;
        button.textContent = "AI izahı al";
      }
    },
  }, "🤖 AI izahı al");
}

// ---------------------------------------------------------------- lesson

async function lessonView(lessonId) {
  let lesson;
  try {
    lesson = await api(`/api/lessons/${lessonId}`);
  } catch (err) {
    alert(err.message);
    return dashboard();
  }

  const resultBox = h("div", { class: "result-box" });
  const errorBox = h("div", { class: "error", style: "display:none" });

  const quizForm = h("form", {
    onsubmit: async (event) => {
      event.preventDefault();
      errorBox.style.display = "none";
      const answers = collectAnswers(quizForm, lesson.quiz.length);
      if (!answers) {
        errorBox.textContent = "Bütün sualları cavablandırın";
        errorBox.style.display = "block";
        return;
      }
      try {
        const result = await api(`/api/lessons/${lessonId}/quiz`, { method: "POST", body: { answers } });
        quizForm.querySelectorAll("input").forEach((input) => (input.disabled = true));
        quizForm.querySelector("button[type=submit]").remove();

        const mistakes = mistakesOf(lesson.quiz, answers, result);
        resultBox.replaceChildren(
          h("div", { class: `verdict ${result.passed ? "ok" : "bad"}` },
            result.passed
              ? `Təbriklər! ${result.score}/${result.total} doğru cavab. Dərs keçildi.`
              : `${result.score}/${result.total} doğru. Dərsi keçmək üçün ən azı 2 sual düzgün olmalıdır.`),
          ...reviewList(lesson.quiz, result),
          aiButton(lesson.id.split("-")[0], mistakes, resultBox),
          h("div", { class: "actions" },
            result.passed
              ? h("button", { class: "primary", onclick: dashboard }, "Dashboarda qayıt")
              : h("button", { class: "primary", onclick: () => lessonView(lessonId) }, "Yenidən cəhd et")));
      } catch (err) {
        errorBox.textContent = err.message;
        errorBox.style.display = "block";
      }
    },
  },
    h("h3", {}, "Yoxlama sualları"),
    lesson.quiz.map(questionBlock),
    errorBox,
    h("button", { type: "submit", class: "primary" }, "Cavabları göndər"));

  show(
    header([h("button", { onclick: dashboard }, "← Dashboard")]),
    h("main", { class: "container" },
      h("p", { class: "muted" }, lesson.subject),
      h("h1", {}, lesson.title),
      lesson.sections.map((section) => h("section", { class: "card" },
        h("h3", {}, section.heading),
        h("p", {}, section.text))),
      h("section", { class: "card" }, quizForm, resultBox)));
}

// ---------------------------------------------------------------- final exam

async function examView(subjectId) {
  let exam;
  try {
    exam = await api(`/api/exam/${subjectId}`);
  } catch (err) {
    alert(err.message);
    return dashboard();
  }

  const resultBox = h("div", { class: "result-box" });
  const errorBox = h("div", { class: "error", style: "display:none" });

  const examForm = h("form", {
    onsubmit: async (event) => {
      event.preventDefault();
      errorBox.style.display = "none";
      const answers = collectAnswers(examForm, exam.questions.length);
      if (!answers) {
        errorBox.textContent = "Bütün sualları cavablandırın";
        errorBox.style.display = "block";
        return;
      }
      try {
        const result = await api(`/api/exam/${subjectId}`, { method: "POST", body: { answers } });
        examForm.querySelectorAll("input").forEach((input) => (input.disabled = true));
        examForm.querySelector("button[type=submit]").remove();

        const pct = Math.round((result.score / result.total) * 100);
        const mistakes = mistakesOf(exam.questions, answers, result);
        resultBox.replaceChildren(
          h("div", { class: `verdict ${result.passed ? "ok" : "bad"}` },
            `Nəticə: ${result.score}/${result.total} (${pct}%). ` +
            (result.passed ? "İmtahan keçildi! 🎉" : "Keçid həddi 60%-dir. Səhv mövzuları təkrar edin.")),
          ...reviewList(exam.questions, result),
          aiButton(subjectId, mistakes, resultBox),
          h("div", { class: "actions" },
            h("button", { class: "primary", onclick: dashboard }, "Dashboarda qayıt"),
            result.passed ? null : h("button", { onclick: () => examView(subjectId) }, "Yenidən cəhd et")));
      } catch (err) {
        errorBox.textContent = err.message;
        errorBox.style.display = "block";
      }
    },
  },
    exam.questions.map(questionBlock),
    errorBox,
    h("button", { type: "submit", class: "primary" }, "İmtahanı bitir"));

  show(
    header([h("button", { onclick: dashboard }, "← Dashboard")]),
    h("main", { class: "container" },
      h("p", { class: "muted" }, "Yekun imtahan"),
      h("h1", {}, `${exam.subject} — imtahan`),
      h("section", { class: "card" }, examForm, resultBox)));
}

// ---------------------------------------------------------------- start

(async function init() {
  try {
    await api("/api/me");
    await dashboard();
  } catch {
    authView("login");
  }
})();
