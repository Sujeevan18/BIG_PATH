const category = document.getElementById("id_category");
const role = document.getElementById("id_role");
const groups = [...role.querySelectorAll("optgroup")];

function showCategoryRoles() {
    const selected = role.value;
    for (const group of groups) {
        const categoryKey = group.querySelector("option").value.split(".")[0];
        group.disabled = group.hidden = categoryKey !== category.value;
    }
    if (selected && selected.split(".")[0] !== category.value) {
        role.value = "";
    }
}

category.addEventListener("change", showCategoryRoles);
showCategoryRoles();
