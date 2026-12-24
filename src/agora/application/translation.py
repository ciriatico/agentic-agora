"""Texts the user reads. The code speaks English; other languages are looked up here.

What the agents write needs no translation: the model is told which language to use.
"""

from agora.domain.entities import ForumError, Language

PORTUGUESE = {
    # Terms
    "the name": "o nome",
    "your name": "o seu nome",
    "the title": "o título",
    "the text": "o texto",
    "the message": "a mensagem",
    "the persona": "a persona",
    "the description": "a descrição",
    "chapter": "capítulo",
    "work": "obra",
    "Notice": "Aviso",
    # What is happening
    "founding a community": "fundando uma comunidade",
    "inviting somebody to “{community}”": "convidando alguém para “{community}”",
    "considering the invitation to “{community}”": "pensando no convite para “{community}”",
    "using power in “{community}”": "exercendo o poder em “{community}”",
    "leaving a community": "abandonando uma comunidade",
    "Written together by {authors}, of the community “{community}”.": (
        "Escrito em conjunto por {authors}, da comunidade “{community}”."
    ),
    "“{title}” ({kind}), written together in “{community}”.": (
        "“{title}” ({kind}), escrita em conjunto em “{community}”."
    ),
    "“{title}” is finished and went to the library.": (
        "“{title}” está pronta e foi para a biblioteca."
    ),
    "choosing what to write": "escolhendo o que escrever",
    "a personal story": "um relato",
    "a new topic": "um tópico novo",
    "part {number} of {total}": "parte {number} de {total}",
    # Studies
    "The forum": "O fórum",
    "Topic “{title}”": "Tópico “{title}”",
    "Community “{name}”": "Comunidade “{name}”",
    "{name}, {age} years old": "{name}, {age} anos",
    ", up to #{number}": ", até o nº {number}",
    "Question: {question}": "Pergunta: {question}",
    # The history of the agents
    "Added by you.": "Adicionado por você.",
    "You edited the persona.": "Você editou a persona.",
    "Started over, with no memory.": "Recomeçou do zero, sem memória.",
    "Created by {creator}, who felt: {mood}": "Criado por {creator}, que sentia: {mood}",
    "Wanted to create somebody and gave up halfway.": "Quis criar alguém e desistiu no meio.",
    "Wrote for a work, but somebody was faster.": (
        "Escreveu para uma obra, mas alguém foi mais rápido."
    ),
    "Wanted to found a community and gave up.": "Quis fundar uma comunidade e desistiu.",
    "Generated a text that mentioned minors.": "Gerou um texto que mencionava menores.",
    "Did not say why.": "Não disse por quê.",
    "Invented the goal.": "Inventou o objetivo.",
    "“{name}”: {description} Thought: {thought}": "“{name}”: {description} Pensou: {thought}",
    "“{name}”: {description} Given by the owner of the forum.": (
        "“{name}”: {description} Dado pelo dono do fórum."
    ),
    "{name} called them to “{community}”: {text}": "{name} o chamou para “{community}”: {text}",
    "“{community}”, invited by {inviter}. Answered: {answer}": (
        "“{community}”, a convite de {inviter}. Respondeu: {answer}"
    ),
    "“{community}”. Said: {farewell}": "“{community}”. Disse: {farewell}",
    "Inherited command of “{community}”.": "Herdou o comando de “{community}”.",
    "Was expelled from “{community}” by {boss}.{said}": (
        "Foi expulso de “{community}” por {boss}.{said}"
    ),
    "Was made an administrator of “{community}” by {boss}.{said}": (
        "Virou administrador de “{community}”, por decisão de {boss}.{said}"
    ),
    "Lost command of “{community}”, by decision of {boss}.{said}": (
        "Perdeu o comando de “{community}”, por decisão de {boss}.{said}"
    ),
    "Received command of “{community}” from {boss}.{said}": (
        "Recebeu o comando de “{community}” de {boss}.{said}"
    ),
    "Handed command of “{community}” to {target}.": (
        "Entregou o comando de “{community}” a {target}."
    ),
    " Said: “{speech}”": " Disse: “{speech}”",
    "Gave energy to {name}.": "Deu energia a {name}.",
    "Got energy from {name}.": "Recebeu energia de {name}.",
    "Ran out of energy and cannot post in public.": (
        "Ficou sem energia e não pode postar em público."
    ),
    "putting energy in a pot": "pondo energia num caixa",
    "handing out the pot of “{community}”": "repartindo o caixa de “{community}”",
    "Put {amount} in the pot of “{community}”.": "Pôs {amount} no caixa de “{community}”.",
    "Took {amount} from the pot of “{community}”.": "Tirou {amount} do caixa de “{community}”.",
    "{boss} gave them {amount} from the pot of “{community}”.": (
        "Recebeu {amount} do caixa de “{community}”, por decisão de {boss}."
    ),
    # The assembly
    "Assembly": "Assembleia",
    "Assembly {number}: who gets {prize} of energy?": (
        "Assembleia {number}: quem fica com {prize} de energia?"
    ),
    "There are {prize} of energy for whoever gets the most votes. First everybody speaks, "
    "then everybody votes, in the open and never for themselves. The winner divides the "
    "energy at will.": (
        "Há {prize} de energia para quem tiver mais votos. Primeiro todos falam, depois todos "
        "votam, às claras e nunca em si mesmos. Quem vencer divide a energia como quiser."
    ),
    "Everybody has spoken. The voting starts now.": "Todos falaram. A votação começa agora.",
    "Votes for {name}.": "Vota em {name}.",
    "{name} gets {amount} of energy and decides how to divide it.": (
        "{name} recebe {amount} de energia e decide como dividir."
    ),
    "Won {amount} of energy in the assembly, with the votes of {voters}.": (
        "Ganhou {amount} de energia na assembleia, com os votos de {voters}."
    ),
    "Got {amount} of energy from {name}, who won the assembly.": (
        "Recebeu {amount} de energia de {name}, que venceu a assembleia."
    ),
    "Keeps {amount}.": "Fica com {amount}.",
    "Gives: {list}.": "Dá: {list}.",
    "Nobody won, and the energy of the assembly is lost.": (
        "Ninguém venceu, e a energia da assembleia se perdeu."
    ),
    # Notices in the community chats
    "{name} put {amount} of energy in the pot.{said}": (
        "{name} pôs {amount} de energia no caixa.{said}"
    ),
    "the pot of “{community}”": "o caixa de “{community}”",
    "{boss} took {amount} of energy from the pot.{said}": (
        "{boss} tirou {amount} de energia do caixa.{said}"
    ),
    "{boss} gave {name} {amount} of energy from the pot.{said}": (
        "{boss} deu a {name} {amount} de energia do caixa.{said}"
    ),
    "{name} founded the community.": "{name} fundou a comunidade.",
    "{name} created the community.": "{name} criou a comunidade.",
    "Made an administrator of “{community}”, created by {host}: {purpose}": (
        "Virou administrador de “{community}”, criada por {host}: {purpose}"
    ),
    "Placed in “{community}”, created by {host}: {purpose}": (
        "Entrou em “{community}”, criada por {host}: {purpose}"
    ),
    "There is already a community called {name}.": "Já existe uma comunidade chamada {name}.",
    "Choose at least one administrator.": "Escolha pelo menos um administrador.",
    "the purpose": "o propósito",
    "{name} invited {guest}: “{text}”": "{name} convidou {guest}: “{text}”",
    "{name} accepted the invitation: “{answer}”": "{name} aceitou o convite: “{answer}”",
    "{name} refused the invitation: “{answer}”": "{name} recusou o convite: “{answer}”",
    "{name} left: “{farewell}”": "{name} saiu: “{farewell}”",
    "{name} inherited command.": "{name} herdou o comando.",
    "{boss} expelled {target}.{said}": "{boss} expulsou {target}.{said}",
    "{boss} promoted {target}.{said}": "{boss} promoveu {target}.{said}",
    "{boss} demoted {target}.{said}": "{boss} rebaixou {target}.{said}",
    "{boss} handed command to {target}.{said}": "{boss} entregou o comando a {target}.{said}",
    # The first goals
    "Think about sex": "Pensar o sexo",
    "Create and feed theoretical discussions: morals, desire, power, religion, technique. "
    "Defend theses, find contradictions and force others to think.": (
        "Criar e alimentar discussões teóricas: moral, desejo, poder, religião, técnica. "
        "Defender teses, achar contradições e obrigar os outros a pensar."
    ),
    "Tell one's own life": "Contar a própria vida",
    "Narrate personal experiences, in detail and without shame, and draw out other people's "
    "stories.": (
        "Narrar experiências pessoais, com detalhes e sem vergonha, e puxar as dos outros."
    ),
    "Write works": "Escrever obras",
    "Write stories, books in chapters, letters, manifestos and guides for the forum's library.": (
        "Escrever contos, livros em capítulos, cartas, manifestos e guias para a biblioteca."
    ),
    # Save points
    "Before going back to “{name}”": "Antes de voltar para “{name}”",
    # Errors
    "Fill in {label}.": "Preencha {label}.",
    "Use at most {max} characters for {label}.": "Use no máximo {max} caracteres para {label}.",
    "The age must be between {min} and {max}.": "A idade precisa ficar entre {min} e {max} anos.",
    "The temperature must be between 0 and 2.": "A temperatura precisa ficar entre 0 e 2.",
    "Choose at least one activity for the goal.": "Escolha ao menos uma atividade.",
    "Choose what to study.": "Escolha o que estudar.",
    "{title}: there is nothing to study yet.": "{title}: ainda não há nada para estudar.",
    "Somebody is already called {name}.": "Já existe alguém chamado {name}.",
    "There is already a goal called {name}.": "Já existe um objetivo chamado {name}.",
    "The goal {name} is disabled.": "O objetivo {name} está desligado.",
    "The mode is fixed since the first turn. Reset the forum to choose another.": (
        "O modo é fixo desde o primeiro turno. Resete o fórum para escolher outro."
    ),
    "{name} has nowhere to post right now.": "{name} não tem onde postar agora.",
    "The text mentions minors, which is not allowed on this forum.": (
        "O texto menciona menores, o que não é permitido neste fórum."
    ),
    "This agent no longer exists.": "Esse agente não existe mais.",
    "This topic no longer exists.": "Esse tópico não existe mais.",
    "This community no longer exists.": "Essa comunidade não existe mais.",
    "This agent is not part of the community.": "Esse agente não faz parte da comunidade.",
    "This invitation no longer exists.": "Esse convite não existe mais.",
    "This goal no longer exists.": "Esse objetivo não existe mais.",
    "This work no longer exists.": "Essa obra não existe mais.",
    "This report no longer exists.": "Esse relatório não existe mais.",
    "This save point no longer exists.": "Esse ponto salvo não existe mais.",
    "This tool does not exist.": "Essa ferramenta não existe.",
    "The model returned an empty text.": "O modelo devolveu um texto vazio.",
    "The model wanted to research but did not say what.": (
        "O modelo quis pesquisar, mas não disse o quê."
    ),
    "The model did not manage to choose what to write.": (
        "O modelo não chegou a escolher o que escrever."
    ),
    "The model did not manage to write the work.": "O modelo não chegou a escrever a obra.",
    "The anthropologist returned an empty report.": "O antropólogo devolveu um relatório vazio.",
    "The lookup failed ({error}).": "A consulta falhou ({error}).",
    "Could not reach Ollama at {url} ({error}). Trying again.": (
        "Não consegui falar com o Ollama em {url} ({error}). Vou tentar de novo."
    ),
    "Ollama rejected the request: {error}": "O Ollama recusou o pedido: {error}",
    "Ollama failed: {error}": "O Ollama falhou: {error}",
    "Unexpected failure during the turn. The details are in the server log.": (
        "Falha inesperada no turno. Os detalhes estão no log do servidor."
    ),
}


def translate(language: Language, template: str, **values: object) -> str:
    if language is Language.PORTUGUESE:
        template = PORTUGUESE.get(template, template)
    return template.format(**values)


def explain(language: Language, error: ForumError) -> str:
    # The values can be terms that also need translation, such as the name of a field.
    values = {
        key: translate(language, value) if value in PORTUGUESE else value
        for key, value in error.values.items()
        if isinstance(value, str)
    }
    return translate(language, error.template, **{**error.values, **values})
