/* Plans page: switch the signed-in user to another plan (billing is simulated). */
(function () {
  document.querySelectorAll("[data-plan]").forEach((button) =>
    button.addEventListener("click", async () => {
      button.disabled = true;
      try {
        const response = await fetch("/api/v1/me/plan", {
          method: "POST",
          headers: { "Content-Type": "application/json", "X-CSRF-Token": BW.csrf() },
          body: JSON.stringify({ plan_code: button.dataset.plan }),
        });
        if (!response.ok) throw new Error((await response.json()).detail || response.statusText);
        window.location.reload();
      } catch (error) {
        button.disabled = false;
        const box = document.getElementById("plan-error");
        box.textContent = error.message;
        box.hidden = false;
      }
    }));
})();
