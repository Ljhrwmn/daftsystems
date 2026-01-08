import disnake


class TicketFormModal(disnake.ui.Modal):
    def __init__(
        self,
        system,
        *,
        ticket_id: str,
        category_id: str,
        questions: list[dict],
    ):
        self.system = system
        self.ticket_id = ticket_id
        self.category_id = category_id
        self.questions = questions

        components = []
        for question in questions:
            style = question.get("style")
            input_style = disnake.TextInputStyle.paragraph if style == "paragraph" else disnake.TextInputStyle.short
            components.append(
                disnake.ui.TextInput(
                    label=str(question.get("label") or "Pergunta")[:45],
                    custom_id=str(question.get("id") or "q"),
                    style=input_style,
                    placeholder=str(question.get("placeholder") or "")[:100] or None,
                    required=bool(question.get("required", True)),
                    max_length=500,
                )
            )
        super().__init__(title="Formulario do ticket", components=components, timeout=300)

    async def callback(self, inter: disnake.ModalInteraction):
        await inter.response.send_message("Criando ticket...", ephemeral=True)
        form_answers = {q["id"]: inter.text_values.get(q["id"], "") for q in self.questions if q.get("id")}
        await self.system.open_ticket_interaction(
            inter,
            self.ticket_id,
            self.category_id,
            form_answers=form_answers,
            form_questions=self.questions,
            loading_sent=True,
        )
