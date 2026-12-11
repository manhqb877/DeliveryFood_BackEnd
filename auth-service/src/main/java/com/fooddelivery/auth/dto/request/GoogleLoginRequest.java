package com.fooddelivery.auth.dto.request;

import jakarta.validation.constraints.NotBlank;
import lombok.Data;

@Data
public class GoogleLoginRequest {
    /** Google ID token (JWT credential) returned by Google Identity Services. */
    @NotBlank
    private String idToken;
}
