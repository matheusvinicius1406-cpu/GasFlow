import React from "react";
import { act, fireEvent, render } from "@testing-library/react-native";

import LoginScreen from "../../src/screens/LoginScreen";

function setup(overrides: Partial<React.ComponentProps<typeof LoginScreen>> = {}) {
  const props: React.ComponentProps<typeof LoginScreen> = {
    onLogin: jest.fn(),
    doLogin: jest.fn(async () => ({ access_token: "a", refresh_token: "r", driver_id: "d" })),
    connectionMode: "lan",
    checking: false,
    onRetryConnection: jest.fn(),
    ...overrides,
  };
  return { props, ...render(<LoginScreen {...props} />) };
}

describe("LoginScreen — acessibilidade", () => {
  it("expõe rótulo acessível nos campos de usuário e senha", () => {
    const { getByLabelText } = setup();
    expect(getByLabelText("Usuário")).toBeTruthy();
    expect(getByLabelText("Senha")).toBeTruthy();
  });

  it("botão de mostrar senha informa rótulo e estado selected", () => {
    const { getByLabelText } = setup();
    const toggle = getByLabelText("Mostrar senha");
    expect(toggle.props.accessibilityState).toMatchObject({ selected: false });

    fireEvent.press(toggle);

    const toggled = getByLabelText("Ocultar senha");
    expect(toggled.props.accessibilityState).toMatchObject({ selected: true });
  });

  it("botão Entrar tem rótulo explícito e estado busy durante o envio", async () => {
    let resolveLogin: (value: {
      access_token: string;
      refresh_token: string;
      driver_id: string;
    }) => void = () => undefined;
    const pending = new Promise<{ access_token: string; refresh_token: string; driver_id: string }>(
      (resolve) => {
        resolveLogin = resolve;
      },
    );
    const doLogin = jest.fn(() => pending);
    const onLogin = jest.fn();
    const { getByLabelText } = setup({ doLogin, onLogin });

    fireEvent.changeText(getByLabelText("Usuário"), "entregador");
    fireEvent.changeText(getByLabelText("Senha"), "Senha123");
    const submit = getByLabelText("Entrar na Área do Entregador");
    expect(submit.props.accessibilityState).toMatchObject({ busy: false, disabled: false });

    fireEvent.press(submit);

    expect(getByLabelText("Entrar na Área do Entregador").props.accessibilityState).toMatchObject({
      busy: true,
      disabled: true,
    });

    await act(async () => {
      resolveLogin({ access_token: "a", refresh_token: "r", driver_id: "d" });
      await pending;
    });
    expect(doLogin).toHaveBeenCalledWith("entregador", "Senha123");
    expect(onLogin).toHaveBeenCalledWith({ access_token: "a", refresh_token: "r", driver_id: "d" });
  });

  it("erro de validação aparece em região viva e campo vazio recebe mensagem", () => {
    const { getByLabelText, getByText } = setup();
    fireEvent.press(getByLabelText("Entrar na Área do Entregador"));
    expect(getByText("Informe o usuário.")).toBeTruthy();
    expect(getByText("Informe a senha.")).toBeTruthy();
  });

  it("estado offline mostra botão de tentar novamente com rótulo", () => {
    const onRetryConnection = jest.fn();
    const { getByLabelText } = setup({ connectionMode: "offline", onRetryConnection });
    const retry = getByLabelText("Tentar conectar novamente");
    fireEvent.press(retry);
    expect(onRetryConnection).toHaveBeenCalled();
  });
});
