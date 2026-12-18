import React from "react";
import { fireEvent, render } from "@testing-library/react-native";

import ConsentScreen from "../../src/screens/ConsentScreen";

describe("ConsentScreen — acessibilidade", () => {
  it("caixa de consentimento tem papel checkbox e estado checked", () => {
    const { getByTestId } = render(<ConsentScreen />);
    const checkbox = getByTestId("consent-checkbox");
    expect(checkbox.props.accessibilityRole).toBe("checkbox");
    expect(checkbox.props.accessibilityLabel).toBe(
      "Concordo com a coleta de localização durante meu horário de trabalho",
    );
    expect(checkbox.props.accessibilityState).toMatchObject({ checked: false });

    fireEvent.press(checkbox);

    expect(getByTestId("consent-checkbox").props.accessibilityState).toMatchObject({
      checked: true,
    });
  });

  it("botão Aceitar fica desabilitado até marcar a caixa", () => {
    const { getByTestId } = render(<ConsentScreen />);
    const accept = getByTestId("consent-accept");
    expect(accept.props.accessibilityLabel).toBe("Aceitar e continuar");
    expect(accept.props.accessibilityState).toMatchObject({ disabled: true });

    fireEvent.press(getByTestId("consent-checkbox"));

    expect(getByTestId("consent-accept").props.accessibilityState).toMatchObject({
      disabled: false,
    });
  });
});
