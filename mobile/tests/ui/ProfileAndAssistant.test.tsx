import React from "react";
import { fireEvent, render } from "@testing-library/react-native";

import AssistantScreen from "../../src/screens/AssistantScreen";
import ProfileScreen from "../../src/screens/ProfileScreen";

describe("ProfileScreen — acessibilidade", () => {
  const baseProps: React.ComponentProps<typeof ProfileScreen> = {
    driverName: "Maria Silva",
    driverId: "abcdef12-3456",
    appVersion: "1.2.5",
    connectionMode: "lan",
    pendingQueue: 2,
    onOpenHistory: jest.fn(),
    onLogout: jest.fn(),
  };

  it("link de histórico e sair expõem papel e rótulo", () => {
    const { getByLabelText } = render(<ProfileScreen {...baseProps} />);
    const history = getByLabelText("Abrir histórico de entregas");
    expect(history.props.accessibilityRole).toBe("button");
    const logout = getByLabelText("Sair da conta");
    expect(logout.props.accessibilityRole).toBe("button");
    expect(logout.props.accessibilityState).toMatchObject({ disabled: false, busy: false });
  });

  it("dados de fila e consentimento aparecem como texto legível", () => {
    const { getByText } = render(<ProfileScreen {...baseProps} />);
    expect(getByText("2 ação(ões) aguardando envio")).toBeTruthy();
    expect(getByText("Não registrado neste aparelho")).toBeTruthy();
  });
});

describe("AssistantScreen — acessibilidade", () => {
  it("campo de mensagem tem rótulo e enviar fica desabilitado vazio", () => {
    const onSend = jest.fn(async () => ({ message: "ok", error: null, conversation_id: "c1" }));
    const { getByLabelText } = render(<AssistantScreen onSend={onSend} />);
    const input = getByLabelText("Mensagem para o assistente");
    expect(input.props.placeholder).toBe("Escreva sua mensagem");

    const send = getByLabelText("Enviar mensagem ao assistente");
    expect(send.props.accessibilityState).toMatchObject({ disabled: true, busy: false });

    fireEvent.changeText(input, "Onde está minha próxima entrega?");
    expect(getByLabelText("Enviar mensagem ao assistente").props.accessibilityState).toMatchObject({
      disabled: false,
    });
  });

  it("offline avisa no banner e mantém envio bloqueado", () => {
    const onSend = jest.fn(async () => ({ message: "ok", error: null, conversation_id: "c1" }));
    const { getByLabelText, getByText } = render(<AssistantScreen onSend={onSend} offline />);
    expect(getByText(/Sem conexão/)).toBeTruthy();
    fireEvent.changeText(getByLabelText("Mensagem para o assistente"), "oi");
    expect(getByLabelText("Enviar mensagem ao assistente").props.accessibilityState).toMatchObject({
      disabled: true,
    });
  });
});
