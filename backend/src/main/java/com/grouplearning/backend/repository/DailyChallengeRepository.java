package com.grouplearning.backend.repository;

import com.grouplearning.backend.entity.DailyChallenge;

import org.springframework.data.jpa.repository.JpaRepository;
import org.springframework.data.jpa.repository.Modifying;
import org.springframework.data.jpa.repository.Query;
import org.springframework.data.repository.query.Param;

import java.time.LocalDate;
import java.util.Optional;
import java.util.UUID;

public interface DailyChallengeRepository
        extends JpaRepository<DailyChallenge, UUID> {

    Optional<DailyChallenge> findByChallengeDate(
            LocalDate challengeDate
    );

    @Modifying
    @Query(
            value = """
                    INSERT INTO daily_challenges (
                        id,
                        challenge_date,
                        question,
                        option_a,
                        option_b,
                        option_c,
                        option_d,
                        correct_option,
                        explanation
                    )
                    VALUES (
                        :id,
                        :challengeDate,
                        :question,
                        :optionA,
                        :optionB,
                        :optionC,
                        :optionD,
                        :correctOption,
                        :explanation
                    )
                    ON CONFLICT (challenge_date)
                    DO NOTHING
                    """,
            nativeQuery = true
    )
    int insertIfAbsent(
            @Param("id")
            UUID id,

            @Param("challengeDate")
            LocalDate challengeDate,

            @Param("question")
            String question,

            @Param("optionA")
            String optionA,

            @Param("optionB")
            String optionB,

            @Param("optionC")
            String optionC,

            @Param("optionD")
            String optionD,

            @Param("correctOption")
            String correctOption,

            @Param("explanation")
            String explanation
    );
}